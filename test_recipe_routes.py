
import pytest
from unittest.mock import patch, MagicMock
from fastapi import FastAPI
from fastapi.testclient import TestClient

import recipe_routes as api
from auth import get_current_user


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[get_current_user] = lambda: {"user_id": 1}

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def mocked_services():
    recipe = {
        "recipe_id": 10,
        "created_for_user_id": 1,
        "title": "Chicken Rice",
        "ingredients": [{"name": "Chicken", "quantity": 200}],
        "instructions": "Cook rice and chicken.",
        "servings": 2,
        "prep_time_minutes": 30,
        "calories": 600,
        "protein_g": 40,
        "carbohydrates_g": 60,
        "fat_g": 20,
    }

    with (
        patch.object(api, "get_connection") as db,
        patch.object(api, "get_recipe", return_value=recipe),
        patch.object(api, "add_to_favorites", return_value={"success": True}),
        patch.object(api, "remove_from_favorites", return_value={"success": True}),
        patch.object(api, "list_favorites", return_value=[{"recipe_id": 10}]),
        patch.object(api, "list_meal_history", return_value=[{"recipe_id": 10}]),
    ):
        db.return_value.__enter__.return_value = MagicMock()
        yield


def test_get_recipe(client, mocked_services):
    r = client.get("/recipes/10")
    assert r.status_code == 200
    assert r.json()["title"] == "Chicken Rice"


def test_save_favorite(client, mocked_services):
    assert client.post("/favorites/10").status_code == 200


def test_delete_favorite(client, mocked_services):
    assert client.delete("/favorites/10").status_code == 200


def test_get_favorites(client, mocked_services):
    r = client.get("/favorites")
    assert r.status_code == 200
    assert len(r.json()) == 1


def test_get_history(client, mocked_services):
    r = client.get("/meal-history")
    assert r.status_code == 200
    assert len(r.json()) == 1


def test_private_recipe_access(client, mocked_services):
    with patch.object(api, "get_recipe", return_value={
        "recipe_id": 10,
        "created_for_user_id": 2,
    }):
        assert client.get("/recipes/10").status_code == 404


def test_unauthorized_favorite_save(client, mocked_services):
    with patch.object(api, "get_recipe", return_value={
        "recipe_id": 10,
        "created_for_user_id": 2,
    }):
        with patch.object(api, "add_to_favorites") as save:
            assert client.post("/favorites/10").status_code == 404
            save.assert_not_called()
