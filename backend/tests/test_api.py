def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "agentcore-api"}


def test_create_and_fetch_customer(client):
    created = client.post(
        "/api/v1/customers",
        json={"full_name": "Asha Kumar", "email": "asha@example.com"},
    )
    assert created.status_code == 201
    customer = created.json()
    assert customer["full_name"] == "Asha Kumar"

    fetched = client.get(f"/api/v1/customers/{customer['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["email"] == "asha@example.com"


def test_duplicate_customer_email_is_rejected(client):
    payload = {"full_name": "Asha Kumar", "email": "asha@example.com"}
    assert client.post("/api/v1/customers", json=payload).status_code == 201
    duplicate = client.post("/api/v1/customers", json=payload)
    assert duplicate.status_code == 409


def test_create_order_requires_existing_customer(client):
    response = client.post(
        "/api/v1/orders",
        json={
            "order_number": "AC-1001",
            "customer_id": "missing-customer",
            "item_name": "Wireless headphones",
            "amount": "2499.00",
        },
    )
    assert response.status_code == 404


def test_create_and_list_order(client):
    customer_response = client.post(
        "/api/v1/customers",
        json={"full_name": "Asha Kumar", "email": "asha@example.com"},
    )
    customer_id = customer_response.json()["id"]
    order_response = client.post(
        "/api/v1/orders",
        json={
            "order_number": "AC-1002",
            "customer_id": customer_id,
            "item_name": "Wireless headphones",
            "amount": "2499.00",
        },
    )
    assert order_response.status_code == 201
    assert order_response.json()["status"] == "placed"

    listed = client.get(f"/api/v1/orders?customer_id={customer_id}")
    assert listed.status_code == 200
    assert len(listed.json()) == 1


def test_list_customers_and_missing_customer(client):
    first = client.post(
        "/api/v1/customers",
        json={"full_name": "Asha Kumar", "email": "asha@example.com"},
    )
    second = client.post(
        "/api/v1/customers",
        json={"full_name": "Ravi Verma", "email": "ravi@example.com"},
    )
    assert first.status_code == 201
    assert second.status_code == 201

    listed = client.get("/api/v1/customers")
    assert listed.status_code == 200
    emails = {item["email"] for item in listed.json()}
    assert emails == {"asha@example.com", "ravi@example.com"}

    missing = client.get("/api/v1/customers/non-existent-id")
    assert missing.status_code == 404


def test_duplicate_customer_email_is_case_insensitive(client):
    assert (
        client.post(
            "/api/v1/customers",
            json={"full_name": "Asha Kumar", "email": "asha@example.com"},
        ).status_code
        == 201
    )
    duplicate = client.post(
        "/api/v1/customers",
        json={"full_name": "Asha Kumar", "email": "ASHA@EXAMPLE.COM"},
    )
    assert duplicate.status_code == 409


def test_fetch_order_by_number_and_missing_order(client):
    customer_id = client.post(
        "/api/v1/customers",
        json={"full_name": "Asha Kumar", "email": "asha@example.com"},
    ).json()["id"]
    created = client.post(
        "/api/v1/orders",
        json={
            "order_number": "AC-2001",
            "customer_id": customer_id,
            "item_name": "Mechanical keyboard",
            "amount": "4999.50",
            "currency": "usd",
        },
    )
    assert created.status_code == 201
    assert created.json()["currency"] == "USD"

    fetched = client.get("/api/v1/orders/AC-2001")
    assert fetched.status_code == 200
    assert fetched.json()["item_name"] == "Mechanical keyboard"
    assert fetched.json()["amount"] == "4999.50"

    missing = client.get("/api/v1/orders/AC-9999")
    assert missing.status_code == 404


def test_duplicate_order_number_is_rejected(client):
    customer_id = client.post(
        "/api/v1/customers",
        json={"full_name": "Asha Kumar", "email": "asha@example.com"},
    ).json()["id"]
    payload = {
        "order_number": "AC-3001",
        "customer_id": customer_id,
        "item_name": "USB-C Dock",
        "amount": "1999.00",
    }
    assert client.post("/api/v1/orders", json=payload).status_code == 201
    duplicate = client.post("/api/v1/orders", json=payload)
    assert duplicate.status_code == 409


def test_validation_rejects_invalid_customer_and_order_inputs(client):
    bad_email = client.post(
        "/api/v1/customers",
        json={"full_name": "Asha Kumar", "email": "not-an-email"},
    )
    assert bad_email.status_code == 422

    short_name = client.post(
        "/api/v1/customers",
        json={"full_name": "A", "email": "asha@example.com"},
    )
    assert short_name.status_code == 422

    customer_id = client.post(
        "/api/v1/customers",
        json={"full_name": "Asha Kumar", "email": "asha@example.com"},
    ).json()["id"]

    zero_amount = client.post(
        "/api/v1/orders",
        json={
            "order_number": "AC-4001",
            "customer_id": customer_id,
            "item_name": "Mouse",
            "amount": "0.00",
        },
    )
    assert zero_amount.status_code == 422

    bad_currency = client.post(
        "/api/v1/orders",
        json={
            "order_number": "AC-4002",
            "customer_id": customer_id,
            "item_name": "Mouse",
            "amount": "500.00",
            "currency": "IN",
        },
    )
    assert bad_currency.status_code == 422
