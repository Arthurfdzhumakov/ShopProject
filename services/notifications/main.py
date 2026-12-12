import os
import json
import time
import pika
from common import db

while True:
    try:
        connection = pika.BlockingConnection(
            pika.URLParameters(os.environ["RABBITMQ_URL"])
        )

        channel = connection.channel()
        channel.queue_declare(
            queue="notifications",
            durable=True
        )
        channel.basic_qos(prefetch_count=1)

        def callback(ch, method, properties, body):
            try:
                event = json.loads(body)
                payment_id = int(event["payment_id"])
                order_id = event["order_id"]
                amount = event["amount"]
            except (ValueError, KeyError, TypeError):
                ch.basic_nack(
                    delivery_tag=method.delivery_tag,
                    requeue=False
                )
                return

            try:
                with db("payments_db") as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            INSERT INTO processed_notifications
                            (payment_id)
                            VALUES (%s)
                            ON CONFLICT DO NOTHING
                            RETURNING payment_id
                        """, (payment_id,))

                        inserted = cur.fetchone()

                if inserted:
                    print(
                        f"NOTIFICATION: Order #{order_id} "
                        f"successfully paid. Amount: {amount} KZT",
                        flush=True
                    )
                else:
                    print(
                        f"DUPLICATE IGNORED: Payment #{payment_id}",
                        flush=True
                    )

                ch.basic_ack(delivery_tag=method.delivery_tag)

            except Exception as error:
                print(f"Processing error: {error}", flush=True)
                time.sleep(3)
                ch.basic_nack(
                    delivery_tag=method.delivery_tag,
                    requeue=True
                )

        channel.basic_consume(
            queue="notifications",
            on_message_callback=callback
        )

        print("Notification Service started", flush=True)
        channel.start_consuming()

    except Exception as error:
        print(f"Connection error: {error}", flush=True)
        time.sleep(5)
