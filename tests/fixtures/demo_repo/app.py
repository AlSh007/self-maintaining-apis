import stripe

stripe.api_key = "sk_test_123"


def charge_customer(token, amount):
    charge = stripe.Charge.create(
        amount=amount,
        currency="usd",
        source=token,
        description="Order payment",
    )
    return charge


def create_customer_with_card(email, token):
    customer = stripe.Customer.create(
        email=email,
        source=token,
    )
    return customer


def list_customer_cards(customer_id):
    sources = stripe.Customer.list_sources(customer_id, object="card")
    return sources
