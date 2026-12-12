import os
import json
import pika

def publish_payment(payment):
    connection = pika.BlockingConnection(
        pika.URLParameters(os.environ["RABBITMQ_URL"])
    )
    try:
        channel = connection.channel()
        channel.queue_declare(
            queue="notifications",
            durable=True
        )
        channel.confirm_delivery()

        channel.basic_publish(
            exchange="",
            routing_key="notifications",
            body=json.dumps({
                "event": "order.paid",
                "order_id": payment["order_id"],
                "payment_id": payment["payment_id"],
                "amount": str(payment["amount"])
            }),
            properties=pika.BasicProperties(delivery_mode=2),
            mandatory=True
        )
    finally:
        connection.close()
