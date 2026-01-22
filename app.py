import os, secrets, sqlite3
from flask import Flask, render_template, request, redirect, session
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = os.environ.get("MINIBIZ_SECRET_KEY") or secrets.token_hex(32)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static/uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

DB = "database.db"
ALLOWED_STATUS = {"جديد", "قيد التنفيذ", "مكتمل"}

def get_conn():
    conn = sqlite3.connect(DB, timeout=10)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn

def init_db():
    with get_conn() as c:
        c.execute("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )""")

        c.execute("""
        CREATE TABLE IF NOT EXISTS products(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            image TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        )""")

        # orders: seller=user_id , buyer_id optional
        c.execute("""
        CREATE TABLE IF NOT EXISTS orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            buyer_id INTEGER,
            product_id INTEGER NOT NULL,
            product_name TEXT NOT NULL,
            price REAL NOT NULL,
            customer_name TEXT NOT NULL,
            customer_phone TEXT NOT NULL,
            notes TEXT,
            status TEXT NOT NULL DEFAULT 'جديد',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(buyer_id) REFERENCES users(id) ON DELETE SET NULL
        )""")
        c.commit()

def require_login():
    return "user_id" in session

def get_user(username):
    with get_conn() as c:
        return c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()

def get_products(user_id):
    with get_conn() as c:
        return c.execute(
            "SELECT id,name,price,image FROM products WHERE user_id=? ORDER BY id DESC",
            (user_id,)
        ).fetchall()
def get_product_full(pid):
    with get_conn() as c:
        return c.execute("""
            SELECT products.id, products.user_id, products.name, products.price, products.image, users.username
            FROM products
            JOIN users ON users.id = products.user_id
            WHERE products.id=?
        """, (pid,)).fetchone()

def cart_get():
    return session.get("cart", [])

def cart_save(cart):
    session["cart"] = cart

def cart_clear():
    session.pop("cart", None)

def cart_seller_id():
    return session.get("cart_seller_id")

def cart_set_seller_id(seller_id):
    session["cart_seller_id"] = seller_id

def cart_clear_seller_id():
    session.pop("cart_seller_id", None)

def get_orders_for_seller(user_id, status=None, limit=None):
    with get_conn() as c:
        base = """
            SELECT id, product_name, price, customer_name, customer_phone, notes, status, created_at
            FROM orders
            WHERE user_id=?
        """
        params = [user_id]
        if status:
            base += " AND status=?"
            params.append(status)
        base += " ORDER BY id DESC"
        if limit:
            base += " LIMIT ?"
            params.append(limit)
        return c.execute(base, tuple(params)).fetchall()

def count_new_orders(user_id):
    with get_conn() as c:
        return c.execute(
            "SELECT COUNT(*) FROM orders WHERE user_id=? AND status='جديد'",
            (user_id,)
        ).fetchone()[0]

def get_orders_for_buyer(buyer_id, status=None):
    with get_conn() as c:
        base = """
            SELECT
                o.id,
                o.product_name,
                o.price,
                o.status,
                o.created_at,
                u.username
            FROM orders o
            JOIN users u ON u.id = o.user_id
            WHERE o.buyer_id = ?
        """
        params = [buyer_id]

        if status:
            base += " AND o.status = ?"
            params.append(status)

        base += " ORDER BY o.id DESC"
        return c.execute(base, tuple(params)).fetchall()
def get_stats(user_id):
    with get_conn() as c:
        total = c.execute("SELECT COUNT(*) FROM orders WHERE user_id=?", (user_id,)).fetchone()[0]
        done = c.execute("SELECT COUNT(*) FROM orders WHERE user_id=? AND status='مكتمل'", (user_id,)).fetchone()[0]
        revenue = c.execute(
            "SELECT COALESCE(SUM(price),0) FROM orders WHERE user_id=? AND status='مكتمل'",
            (user_id,)
        ).fetchone()[0]
    return total, done, revenue

@app.route("/", methods=["GET","POST"])
def login():
    msg = None
    if request.method == "POST":
        u = (request.form.get("username") or "").strip()
        p = request.form.get("password") or ""
        user = get_user(u)
        if user and check_password_hash(user[2], p):
            session["user_id"] = user[0]
            session["username"] = user[1]
            return redirect("/dashboard")
        msg = "اسم المستخدم أو كلمة المرور خطأ ❌"
    return render_template("login.html", msg=msg)

@app.route("/register", methods=["GET","POST"])
def register():
    msg = None
    if request.method == "POST":
        u = (request.form.get("username") or "").strip()
        p = request.form.get("password") or ""
        if not u or not p:
            msg = "اكتب اسم مستخدم وكلمة مرور ❌"
            return render_template("register.html", msg=msg)

        try:
            with get_conn() as c:
                c.execute(
                    "INSERT INTO users(username,password) VALUES(?,?)",
                    (u, generate_password_hash(p))
                )
                c.commit()
            msg = "✅ تم إنشاء الحساب! روح سجل دخول"
        except sqlite3.IntegrityError:
            msg = "❌ اسم المستخدم مستخدم مسبقاً"
        except Exception:
            msg = "❌ صار خطأ غير متوقع"

    return render_template("register.html", msg=msg)

@app.route("/dashboard")
def dashboard():
    if not require_login():
        return redirect("/")

    total, done, revenue = get_stats(session["user_id"])
    new_count = count_new_orders(session["user_id"])
    recent_orders = get_orders_for_seller(session["user_id"], limit=5)

    return render_template(
        "dashboard.html",
        username=session["username"],
        total=total, done=done, revenue=revenue,
        new_count=new_count,
        orders=recent_orders
    )

@app.route("/orders")
def orders_page():
    if not require_login():
        return redirect("/")

    status = request.args.get("status")
    if status and status not in ALLOWED_STATUS:
        status = None

    total, done, revenue = get_stats(session["user_id"])
    orders = get_orders_for_seller(session["user_id"], status=status)

    return render_template(
        "orders.html",
        username=session["username"],
        total=total, done=done, revenue=revenue,
        orders=orders,
        current_status=status
    )

@app.route("/products")
def products_page():
    if not require_login():
        return redirect("/")

    products = get_products(session["user_id"])
    return render_template("products.html", username=session["username"], products=products)

@app.route("/add", methods=["POST"])
def add_product():
    if not require_login():
        return redirect("/")

    name = (request.form.get("name") or "").strip()
    price_raw = request.form.get("price") or "0"

    try:
        price = float(price_raw)
    except:
        return redirect("/products")

    if not name or price < 0:
        return redirect("/products")

    file = request.files.get("image")
    filename = None
    if file and file.filename:
        filename = secure_filename(file.filename)
        file.save(os.path.join(UPLOAD_FOLDER, filename))

    with get_conn() as c:
        c.execute(
            "INSERT INTO products(user_id,name,price,image) VALUES(?,?,?,?)",
            (session["user_id"], name, price, filename)
        )
        c.commit()

    return redirect("/products")

@app.route("/delete/<int:pid>")
def delete_product(pid):
    if not require_login():
        return redirect("/")

    with get_conn() as c:
        row = c.execute(
            "SELECT image FROM products WHERE id=? AND user_id=?",
            (pid, session["user_id"])
        ).fetchone()

        c.execute("DELETE FROM products WHERE id=? AND user_id=?", (pid, session["user_id"]))
        c.commit()

    if row and row[0]:
        img_path = os.path.join(UPLOAD_FOLDER, row[0])
        if os.path.exists(img_path):
            try:
                os.remove(img_path)
            except:
                pass

    return redirect("/products")

@app.route("/orders/<int:oid>/status/<status>")
def change_status(oid, status):
    if not require_login():
        return redirect("/")

    if status not in ALLOWED_STATUS:
        return redirect("/orders")

    with get_conn() as c:
        c.execute(
            "UPDATE orders SET status=? WHERE id=? AND user_id=?",
            (status, oid, session["user_id"])
        )
        c.commit()

    return redirect("/orders")


@app.route("/orders/delete/<int:oid>")
def delete_order(oid):
    if not require_login():
        return redirect("/")

    with get_conn() as c:
        c.execute("DELETE FROM orders WHERE id=? AND user_id=?", (oid, session["user_id"]))
        c.commit()

    return redirect("/orders")

# ✅ السوق: كل المنتجات من كل البائعين
@app.route("/market")
def market():
    q = (request.args.get("q") or "").strip()
    sort = (request.args.get("sort") or "").strip()

    base_sql = """
        SELECT p.id, p.name, p.price, p.image, u.username
        FROM products p
        JOIN users u ON u.id = p.user_id
    """
    params = []

    if q:
        base_sql += " WHERE p.name LIKE ?"
        params.append(f"%{q}%")

    if sort == "price_asc":
        base_sql += " ORDER BY p.price ASC, p.id DESC"
    elif sort == "price_desc":
        base_sql += " ORDER BY p.price DESC, p.id DESC"
    else:
        base_sql += " ORDER BY p.id DESC"

    with get_conn() as c:
        items = c.execute(base_sql, tuple(params)).fetchall()

    return render_template("market.html", items=items, username=session.get("username"), q=q, sort=sort)

# ✅ طلباتي: الطلبات التي طلبتها كمشتري
@app.route("/my-orders")
def my_orders():
    if not require_login():
        return redirect("/")

    status = request.args.get("status")
    if status and status not in ALLOWED_STATUS:
        status = None

    orders = get_orders_for_buyer(session["user_id"], status)

    return render_template(
        "my_orders.html",
        username=session.get("username"),
        orders=orders,
        current_status=status,
        active="myorders"
    )
# ✅ متجر شخص (عرض منتجاته)
@app.route("/shop/<username>")
def shop(username):
    user = get_user(username)
    if not user:
        return "المتجر غير موجود ❌"

    q = (request.args.get("q") or "").strip()
    sort = (request.args.get("sort") or "").strip()

    base_sql = "SELECT id,name,price,image FROM products WHERE user_id=?"
    params = [user[0]]

    if q:
        base_sql += " AND name LIKE ?"
        params.append(f"%{q}%")

    if sort == "price_asc":
        base_sql += " ORDER BY price ASC, id DESC"
    elif sort == "price_desc":
        base_sql += " ORDER BY price DESC, id DESC"
    else:
        base_sql += " ORDER BY id DESC"

    with get_conn() as c:
        products = c.execute(base_sql, tuple(params)).fetchall()

    # رابط المتجر الكامل (ينفع للـ QR)
    shop_url = request.url_root.rstrip("/") + f"/shop/{username}"

    return render_template(
        "shop.html",
        shop_username=username,
        products=products,
        shop_url=shop_url,
        q=q,
        sort=sort
    )

# ✅ طلب منتج: يتطلب تسجيل دخول
@app.route("/order/<int:pid>", methods=["GET", "POST"])
def order(pid):
    # 🔐 لازم يكون مسجل دخول
    if not require_login():
        return redirect("/")

    with get_conn() as c:
        row = c.execute(
            "SELECT user_id, name, price, image FROM products WHERE id=?",
            (pid,)
        ).fetchone()

    if not row:
        return "المنتج غير موجود ❌"

    owner, pname, price, image = row
    msg = None

    if request.method == "POST":
        cname = (request.form.get("customer_name") or "").strip()
        phone = (request.form.get("customer_phone") or "").strip()
        notes = (request.form.get("notes") or "").strip()

        if not cname or not phone:
            msg = "اكتب الاسم والرقم ❌"
        else:
            with get_conn() as c:
                c.execute("""
                    INSERT INTO orders(
                        user_id,
                        buyer_id,
                        product_id,
                        product_name,
                        price,
                        customer_name,
                        customer_phone,
                        notes,
                        status
                    )
                    VALUES (?,?,?,?,?,?,?,?,?)
                """, (
                    owner,                 # البائع
                    session["user_id"],    # المشتري (المسجل دخول)
                    pid,
                    pname,
                    price,
                    cname,
                    phone,
                    notes,
                    "جديد"
                ))
                c.commit()

            return redirect("/thanks")

    return render_template(
        "order.html",
        product=(pid, pname, price, image),
        msg=msg,
        username=session.get("username")
    )

@app.route("/thanks")
def thanks():
    return render_template("thanks.html", username=session.get("username"))
@app.route("/add-to-cart/<int:pid>")
def add_to_cart(pid):
    if not require_login():
        return redirect("/")

    row = get_product_full(pid)
    if not row:
        return redirect("/market")

    prod_id, seller_id, name, price, image, seller_username = row

    cart = cart_get()

    # ✅ سلة لبائع واحد فقط
    current_seller = cart_seller_id()
    if cart and current_seller and current_seller != seller_id:
        # إذا حاول يضيف من بائع ثاني -> نفرغ السلة أول (سلوك بسيط وواضح)
        cart_clear()
        cart_clear_seller_id()
        cart = []

    if not cart:
        cart_set_seller_id(seller_id)

    # ✅ إذا المنتج موجود بالسلة: زيد الكمية
    found = False
    for it in cart:
        if it["id"] == prod_id:
            it["qty"] += 1
            found = True
            break

    if not found:
        cart.append({
            "id": prod_id,
            "name": name,
            "price": float(price),
            "image": image,
            "seller_id": seller_id,
            "seller_username": seller_username,
            "qty": 1
        })

    cart_save(cart)
    return redirect("/cart")


@app.route("/cart")
def cart_page():
    if not require_login():
        return redirect("/")

    cart = cart_get()
    total = 0.0
    seller_username = None

    for it in cart:
        total += it["price"] * it["qty"]
        seller_username = it.get("seller_username") or seller_username

    return render_template(
        "cart.html",
        username=session["username"],
        cart=cart,
        total=round(total, 2),
        seller_username=seller_username
    )


@app.route("/cart/remove/<int:pid>")
def cart_remove(pid):
    if not require_login():
        return redirect("/")

    cart = cart_get()
    new_cart = []
    for it in cart:
        if it["id"] == pid:
            continue
        new_cart.append(it)

    cart_save(new_cart)

    if len(new_cart) == 0:
        cart_clear_seller_id()

    return redirect("/cart")
@app.route("/cart/inc/<int:pid>")
def cart_inc(pid):
    if not require_login():
        return redirect("/")
    cart = cart_get()
    for it in cart:
        if it["id"] == pid:
            it["qty"] += 1
            break
    cart_save(cart)
    return redirect("/cart")

@app.route("/cart/dec/<int:pid>")
def cart_dec(pid):
    if not require_login():
        return redirect("/")

    cart = cart_get()
    for it in cart:
        if it["id"] == pid:
            it["qty"] -= 1
            break

    cart = [it for it in cart if it["qty"] > 0]
    cart_save(cart)

    if len(cart) == 0:
        cart_clear_seller_id()

    return redirect("/cart")


@app.route("/cart/clear")
def cart_clear_route():
    if not require_login():
        return redirect("/")

    cart_clear()
    cart_clear_seller_id()
    return redirect("/cart")


@app.route("/checkout", methods=["POST"])
def checkout():
    if not require_login():
        return redirect("/")

    cart = cart_get()
    if not cart:
        return redirect("/cart")

    cname = (request.form.get("customer_name") or "").strip()
    phone = (request.form.get("customer_phone") or "").strip()
    notes = (request.form.get("notes") or "").strip()

    if not cname or not phone:
        # نرجع للسلة مع رسالة (بأبسط شكل: نستخدم query param)
        return redirect("/cart?err=1")

    buyer_id = session["user_id"]

    # ✅ كل عنصر بالسلة يتحول لطلب/طلبات (حسب qty)
    with get_conn() as c:
        for it in cart:
            seller_id = it["seller_id"]
            for _ in range(int(it["qty"])):
                c.execute("""
                    INSERT INTO orders(user_id,buyer_id,product_id,product_name,price,customer_name,customer_phone,notes)
                    VALUES(?,?,?,?,?,?,?,?)
                """, (seller_id, buyer_id, it["id"], it["name"], it["price"], cname, phone, notes))
        c.commit()

    cart_clear()
    cart_clear_seller_id()
    return redirect("/thanks")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

# ... كل كودك + routes فوق

with app.app_context():
    init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
