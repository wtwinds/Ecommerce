from flask import Flask, render_template, request, redirect, session, url_for, flash
from pymongo import MongoClient
from config import MONGO_URI, SECRET_KEY
from bson.objectid import ObjectId
import requests
import random


app = Flask(__name__)
app.secret_key = SECRET_KEY

client = MongoClient(MONGO_URI)
db = client["Shopnest"]

users_collection = db["users"]
cart_collection = db["cart"]   # ✅ NEW COLLECTION


# LOGIN
@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        name = request.form["name"]
        password = request.form["password"]

        user = users_collection.find_one({"name": name})

        if user:
            if user["password"] == password:
                session["user"] = name
                return redirect("/home")
            else:
                return "Invalid Password"
        else:
            users_collection.insert_one({
                "name": name,
                "password": password
            })
            session["user"] = name
            return redirect("/home")

    return render_template("login.html")

#MIN Price
def extract_price(value):
    if not value:
        return 0

    val = str(value).replace("₹", "").replace(",", "").strip()

    # range case (200 – 800)
    if "-" in val or "–" in val:
        val = val.replace("–", "-")
        return float(val.split("-")[0].strip())   # take minimum price

    try:
        return float(val)
    except:
        return 0


# Home
import random

@app.route("/home")
def home():
    if "user" not in session:
        return redirect(url_for("login"))

    collections = ["grocery", "beauty", "kitchen", "electronics", "stationery"]

    all_products = []

    for col in collections:
        docs = list(db[col].find())
        for p in docs:
            name = (
                p.get("Product Name")
                or p.get("Kitchen Item")
                or p.get("Item Name")
            )

            price = (
                p.get("Price (INR)")
                or p.get("Price (₹)")
                or p.get("Approx Price Range")
            )

            desc = p.get("Description", "")

            all_products.append({
                "name": name,
                "price": price,
                "desc": desc,
                "category": col,
                "id": str(p["_id"])
            })

    # RANDOMIZE
    random.shuffle(all_products)

    trending = all_products[:8]  # show 8 products

    return render_template("home.html",
                           user=session["user"],
                           trending=trending)

# CATEGORY PAGE
@app.route("/category/<name>")
def category(name):
    if "user" not in session:
        return redirect(url_for("login"))

    collection = db[name]
    products = list(collection.find())

    return render_template("category.html",
                           user=session["user"],
                           products=products,
                           category=name.capitalize())


# PRODUCT DETAIL
@app.route("/product/<category>/<product_id>")
def product_detail(category, product_id):
    if "user" not in session:
        return redirect(url_for("login"))

    collection = db[category]
    product = collection.find_one({"_id": ObjectId(product_id)})

    return render_template("product_detail.html",
                           user=session["user"],
                           product=product,
                           category=category)


# ✅ ADD TO CART
@app.route("/add_to_cart/<category>/<product_id>")
def add_to_cart(category, product_id):
    if "user" not in session:
        return redirect(url_for("login"))

    collection = db[category]
    product = collection.find_one({"_id": ObjectId(product_id)})

    cart_collection.insert_one({
        "username": session["user"],
        "product_id": str(product["_id"]),
        "category": category,
        "product_name": product.get("Product Name")
            or product.get("Kitchen Item")
            or product.get("Item Name"),
        "price": product.get("Price (INR)")
            or product.get("Price (₹)")
            or product.get("Approx Price Range"),
        "description": product.get("Description")
    })

    flash("Added to Cart")

    return redirect(url_for("product_detail",
                        category=category,
                        product_id=product_id))

# ✅ CART PAGE
@app.route("/cart")
def cart():
    if "user" not in session:
        return redirect(url_for("login"))

    items = list(cart_collection.find({"username": session["user"]}))

    return render_template("cart.html",
                           user=session["user"],
                           items=items)

# REMOVE FROM CART
@app.route("/remove_from_cart/<cart_id>")
def remove_from_cart(cart_id):
    if "user" not in session:
        return redirect(url_for("login"))

    cart_collection.delete_one({
        "_id": ObjectId(cart_id),
        "username": session["user"]
    })

    return redirect(url_for("cart"))

# BUY / PAYMENT route
@app.route("/pay/<category>/<product_id>")
def pay(category, product_id):
    if "user" not in session:
        return redirect(url_for("login"))

    product = db[category].find_one({"_id": ObjectId(product_id)})

    raw_price = (
        product.get("Price (INR)")
        or product.get("Price (₹)")
        or product.get("Approx Price Range")
    )

    price = extract_price(raw_price)

    # BANK API CALL
    res = requests.post(
        "https://bank-stock-web.onrender.com/bank/api/pay",  
        json={
            "username": session["user"],
            "amount": price,
            "merchant": "ShopNest"
        }
    )

    # data = res.json()
    try:
       data = res.json()
    except:
        flash("Bank server error. Try again.")
        return redirect(url_for("product_detail",
                                category=category,
                                product_id=product_id))

    if data.get("status") == "success":
        flash("Payment Successful")
    else:
        flash(data.get("msg", "Payment Failed"))

    return redirect(url_for("product_detail",
                            category=category,
                            product_id=product_id))


#Checkout route
# Checkout route (BANK LOGIN INSIDE CHECKOUT)
@app.route("/checkout/<category>/<product_id>", methods=["GET", "POST"])
def checkout(category, product_id):
    if "user" not in session:
        return redirect(url_for("login"))

    # ---------------- POST = BANK LOGIN ----------------
    if request.method == "POST":
        login_id = request.form.get("login_id")
        password = request.form.get("password")

        try:
            res = requests.post(
                "https://bank-stock-web.onrender.com/bank/api/login",
                json={
                    "login_id": login_id,
                    "password": password
                },
                timeout=5
            )

            data = res.json()

        except:
            flash("Bank server not responding")
            return redirect(request.url)

        # ❌ Invalid bank login
        if data.get("status") != "success":
            flash("Invalid Bank Credentials")
            return redirect(request.url)

        # ✅ Valid bank login → proceed payment
        return redirect(url_for("pay",
                                category=category,
                                product_id=product_id))

    # ---------------- GET = SHOW LOGIN UI ----------------
    product = db[category].find_one({"_id": ObjectId(product_id)})

    raw_price = (
        product.get("Price (INR)")
        or product.get("Price (₹)")
        or product.get("Approx Price Range")
    )

    price = extract_price(raw_price)

    return render_template("checkout.html",
                           user=session["user"],
                           product=product,
                           category=category,
                           product_id=product_id,
                           price=price)
# @app.route("/checkout/<category>/<product_id>")
# def checkout(category, product_id):
#     if "user" not in session:
#         return redirect(url_for("login"))

#     product = db[category].find_one({"_id": ObjectId(product_id)})

#     raw_price = (
#         product.get("Price (INR)")
#         or product.get("Price (₹)")
#         or product.get("Approx Price Range")
#     )

#     price = extract_price(raw_price)

#     return render_template(
#         "checkout.html",
#         user=session["user"],
#         product=product,
#         category=category,
#         product_id=product_id,
#         price=price
#     )


# LOGOUT
@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect(url_for("login"))


if __name__ == "__main__":
    app.run(debug=True)
