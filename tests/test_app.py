import os
import tempfile
import unittest

from app import app, init_db, create_user, code_digest, get_db


class LoyaltyAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        app.config.update(TESTING=True, DATABASE=os.path.join(self.tmp.name, "test.db"),
                          SECRET_KEY="test-secret", CODE_PEPPER="test-pepper")
        self.client = app.test_client()
        with app.app_context():
            init_db()
            self.admin_id = create_user("Admin", "admin@test.local", "AdminPass123!", "admin")
            self.user_id = create_user("Customer", "customer@test.local", "CustomerPass123!")
            db = get_db()
            self.product_id = db.execute("INSERT INTO products(name,points_per_box) VALUES('Soap',25)").lastrowid
            self.batch_id = db.execute("INSERT INTO code_batches(name,product_id,quantity,created_at) VALUES('Test batch',?,1,'2026-01-01')", (self.product_id,)).lastrowid
            self.code = "TEST-ONE-TIME-CODE"
            db.execute("INSERT INTO reward_codes(code_hash,batch_id) VALUES(?,?)", (code_digest(self.code), self.batch_id))
            db.execute("INSERT INTO rewards(name,points_cost) VALUES('Voucher',20)")
            db.commit()

    def tearDown(self):
        self.tmp.cleanup()

    def login(self, email, password):
        return self.client.post("/login", data={"email": email, "password": password}, follow_redirects=True)

    def test_customer_can_claim_code_once(self):
        self.login("customer@test.local", "CustomerPass123!")
        response = self.client.post("/claim", data={"code": self.code}, follow_redirects=True)
        self.assertIn(b"Code accepted", response.data)
        with app.app_context():
            db = get_db()
            self.assertEqual(db.execute("SELECT points_balance FROM users WHERE id=?", (self.user_id,)).fetchone()[0], 25)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ledger WHERE user_id=?", (self.user_id,)).fetchone()[0], 1)
        self.client.post("/claim", data={"code": self.code}, follow_redirects=True)
        with app.app_context():
            self.assertEqual(get_db().execute("SELECT points_balance FROM users WHERE id=?", (self.user_id,)).fetchone()[0], 25)

    def test_admin_route_requires_admin(self):
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 403)
        self.login("customer@test.local", "CustomerPass123!")
        self.assertEqual(self.client.get("/admin").status_code, 403)

    def test_reward_request_deducts_points(self):
        with app.app_context():
            db = get_db()
            db.execute("UPDATE users SET points_balance=100 WHERE id=?", (self.user_id,))
            db.commit()
        self.login("customer@test.local", "CustomerPass123!")
        self.client.post("/redeem/1", follow_redirects=True)
        with app.app_context():
            db = get_db()
            self.assertEqual(db.execute("SELECT points_balance FROM users WHERE id=?", (self.user_id,)).fetchone()[0], 80)
            self.assertEqual(db.execute("SELECT status FROM redemptions").fetchone()[0], "pending")

    def test_batch_void_prevents_claim(self):
        with app.app_context():
            db = get_db()
            db.execute("UPDATE code_batches SET is_void=1 WHERE id=?", (self.batch_id,))
            db.commit()
        self.login("customer@test.local", "CustomerPass123!")
        response = self.client.post("/claim", data={"code": self.code}, follow_redirects=True)
        self.assertIn(b"voided", response.data)
        with app.app_context():
            self.assertEqual(get_db().execute("SELECT points_balance FROM users WHERE id=?", (self.user_id,)).fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
