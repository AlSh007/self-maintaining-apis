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


def create_customer_without_card(email):
    # Post-migration shape from the change's own migration_example: no
    # `source=` kwarg, so this must NOT be flagged.
    customer = stripe.Customer.create(email=email)
    return customer


def list_customer_cards(customer_id):
    sources = stripe.Customer.list_sources(customer_id, object="card")
    return sources
