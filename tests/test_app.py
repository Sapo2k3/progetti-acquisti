"""Test di integrazione leggeri: parsing componenti, carrello e API con provider DEMO."""
from dataclasses import replace

from fastapi.testclient import TestClient

from progetti_acquisti.cart import CartItem, add_to_cart_urls
from progetti_acquisti.config import load_env
from progetti_acquisti.db import Database
from progetti_acquisti.search_provider import parse_delivery_days
from progetti_acquisti.services import parse_component_line
from progetti_acquisti.web import create_app


def test_parse_component_line():
    assert parse_component_line("3 viti M4 da 20 mm") == ("viti M4 da 20 mm", 3)
    assert parse_component_line("saldatore a stagno") == ("saldatore a stagno", 1)
    assert parse_component_line("- cavetti jumper x10") == ("cavetti jumper", 10)
    assert parse_component_line("resistenze 220 ohm 20 pz") == ("resistenze 220 ohm", 20)


def test_parse_delivery_days():
    assert parse_delivery_days("Di solito spedito entro 1-2 giorni") == 2
    assert parse_delivery_days("Consegna domani") == 1
    assert parse_delivery_days("Disponibile tra 2 settimane") == 14
    assert parse_delivery_days(None) is None


def test_cart_url_contains_asins_and_tag():
    urls = add_to_cart_urls([CartItem("B000111", 2), CartItem("B000222", 1), CartItem("DEMO1", 1, is_demo=True)],
                            "www.amazon.it", "mytag-21")
    assert len(urls) == 1
    u = urls[0]
    assert u.startswith("https://www.amazon.it/gp/aws/cart/add.html?")
    assert "ASIN.1=B000111&Quantity.1=2" in u and "ASIN.2=B000222&Quantity.2=1" in u
    assert "DEMO1" not in u and "AssociateTag=mytag-21" in u


def test_api_flow_with_demo_provider():
    env = replace(load_env(), provider="demo", access_key="", secret_key="", partner_tag="")
    client = TestClient(create_app(env, Database(":memory:")))

    assert client.get("/api/status").json()["demo"] is True
    p = client.post("/api/projects", json={"name": "Stazione meteo", "budget": 30}).json()
    view = client.post(f"/api/projects/{p['id']}/components",
                       json={"text": "kit Arduino Uno\n3 viti M4 da 20 mm\nsaldatore a stagno"}).json()
    comps = view["components"]
    assert len(comps) == 3 and all(c["status"] == "trovato" for c in comps)
    assert all(5 <= len(c["candidates"]) <= 10 for c in comps)
    assert comps[1]["quantity"] == 3

    view = client.put(f"/api/projects/{p['id']}", json={"mode": "budget"}).json()
    assert view["plan"]["total"] <= 30
    assert view["plan"]["difference"] == round(30 - view["plan"]["total"], 2)

    # sostituzione manuale di un candidato
    comp = comps[0]
    other = comp["candidates"][-1]
    view = client.post(f"/api/components/{comp['id']}/select", json={"candidate_id": other["id"]}).json()
    assert view["components"][0]["locked_candidate_id"] == other["id"]

    # esclusione di un articolo
    view = client.put(f"/api/components/{comps[2]['id']}", json={"excluded": True}).json()
    assert view["components"][2]["excluded"]
    assert str(comps[2]["id"]) not in view["plan"]["selections"]
    assert view["components"][2]["selected_candidate_id"] is None

    cart = client.post(f"/api/projects/{p['id']}/cart").json()["cart"]
    assert cart["urls"] == []  # i prodotti demo non vanno nel carrello reale

    s = client.put("/api/settings", json={"weight_price": 0.9}).json()
    assert s["values"]["weight_price"] == 0.9
    assert client.delete(f"/api/projects/{p['id']}").json()["ok"]
