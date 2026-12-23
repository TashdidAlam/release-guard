from app.models import Product

SAMPLE_PRODUCTS = [
    Product(id="KEY-75", name="Mechanical keyboard", price_cents=8900, stock=24),
    Product(id="MOU-WL", name="Wireless mouse", price_cents=3450, stock=40),
    Product(id="MON-27", name='27" monitor', price_cents=27900, stock=6),
    Product(id="DOC-TB", name="Thunderbolt dock", price_cents=18900, stock=4),
    Product(id="CAM-HD", name="HD webcam", price_cents=5900, stock=15),
    Product(id="STA-AL", name="Laptop stand", price_cents=4200, stock=2),
    Product(id="HEA-NC", name="Noise cancelling headset", price_cents=14900, stock=11),
    Product(id="CAB-C2", name="USB-C cable, 2 m", price_cents=1200, stock=120),
]
