import unicodedata
from flask import url_for
from eapp.menu import PRODUCTS


def normalized(value):
    text = unicodedata.normalize("NFD", value.strip().casefold().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c))


def product(key, name, unit, price, image_file=None):
    title = normalized(name).replace("ca phe", "cafe")
    category, detail, photo = "other", unit, 0
    for label, _, _, group, description, number in PRODUCTS:
        if normalized(label).replace("ca phe", "cafe") == title:
            category, detail, photo = group, description, number
            break
    else:
        if normalized(unit) in ("ly", "coc", "tach", "chai", "lon"):
            category = "coffee" if "cafe" in title else "tea"
        elif title.startswith("banh") or normalized(unit) in ("cai", "lat", "mieng"):
            category = "snack"
    image=(url_for("static",filename="uploads/dishes/"+image_file) if image_file
           else url_for("static",filename=f"img/{photo}.webp") if photo else None)
    return dict(id=key, name=name, unit=unit, price=price, category=category,
                description=detail, image=image)


def summary(items, quantities, rate):
    lookup = {str(i["id"]): i for i in items}
    lines = []
    for key, quantity in quantities.items():
        item = lookup.get(key)
        if item:
            lines.append(dict(item, quantity=quantity, amount=item["price"] * quantity))
    subtotal = sum(row["amount"] for row in lines)
    fee = (subtotal * rate + 5000) // 10000
    return dict(items=lines, count=sum(row["quantity"] for row in lines),
                subtotal=subtotal, rate_bp=rate, fee=fee, total=subtotal + fee,
                unavailable=[key for key in quantities if key not in lookup])
