from delivery.ledger import AudioDelivery, DeliveryLedger


class UnknownDelivery(LookupError):
    pass


def replay_audio(ledger: DeliveryLedger, delivery_id: int) -> AudioDelivery:
    delivery = ledger.find(delivery_id)
    if delivery is None:
        raise UnknownDelivery('delivery does not exist')
    return delivery
