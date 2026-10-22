import os
import sys
import uuid
import unittest
from pathlib import Path

# Add backend directory to sys.path
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from main import app
from app.core.database import SessionLocal
from app.models.user import User
from app.core.security import hash_password, create_access_token

class TestAuthPasswordChange(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.db = SessionLocal()
        cls.test_email = f"test_pwd_{uuid.uuid4().hex[:8]}@vit.edu"
        cls.original_password = "OldStrongPassword123!"
        
        # Create test user in DB
        cls.user = User(
            id=uuid.uuid4(),
            email=cls.test_email,
            hashed_password=hash_password(cls.original_password),
            full_name="Dr. Test User",
            token_version=1,
        )
        cls.db.add(cls.user)
        cls.db.commit()
        cls.db.refresh(cls.user)
        
        # Issue initial token
        cls.initial_token = create_access_token(data={"sub": str(cls.user.id), "token_version": 1})

    @classmethod
    def tearDownClass(cls):
        # Cleanup
        try:
            u = cls.db.get(User, cls.user.id)
            if u:
                cls.db.delete(u)
                cls.db.commit()
        finally:
            cls.db.close()

    def test_01_wrong_current_password(self):
        headers = {"Authorization": f"Bearer {self.initial_token}"}
        payload = {
            "current_password": "WrongPassword999!",
            "new_password": "NewStrongPassword123!",
            "confirm_password": "NewStrongPassword123!"
        }
        res = self.client.post("/api/auth/change-password", json=payload, headers=headers)
        self.assertEqual(res.status_code, 401)
        self.assertIn("Current password is incorrect", res.json()["detail"])

    def test_02_weak_new_password(self):
        headers = {"Authorization": f"Bearer {self.initial_token}"}
        payload = {
            "current_password": self.original_password,
            "new_password": "weak",
            "confirm_password": "weak"
        }
        res = self.client.post("/api/auth/change-password", json=payload, headers=headers)
        self.assertEqual(res.status_code, 422)

    def test_03_password_mismatch(self):
        headers = {"Authorization": f"Bearer {self.initial_token}"}
        payload = {
            "current_password": self.original_password,
            "new_password": "NewStrongPassword123!",
            "confirm_password": "DifferentPassword123!"
        }
        res = self.client.post("/api/auth/change-password", json=payload, headers=headers)
        self.assertEqual(res.status_code, 422)
        self.assertIn("do not match", str(res.json()))

    def test_04_password_same_as_current(self):
        headers = {"Authorization": f"Bearer {self.initial_token}"}
        payload = {
            "current_password": self.original_password,
            "new_password": self.original_password,
            "confirm_password": self.original_password
        }
        res = self.client.post("/api/auth/change-password", json=payload, headers=headers)
        self.assertEqual(res.status_code, 422)
        self.assertIn("different from current", str(res.json()))

    def test_05_password_change_success(self):
        headers = {"Authorization": f"Bearer {self.initial_token}"}
        self.new_password = "BrandNewStrongPassword456@"
        payload = {
            "current_password": self.original_password,
            "new_password": self.new_password,
            "confirm_password": self.new_password
        }
        res = self.client.post("/api/auth/change-password", json=payload, headers=headers)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "success")
        self.assertIn("Password changed successfully", data["message"])
        self.assertEqual(data["token_version"], 2)

    def test_06_old_password_rejected_at_login(self):
        login_res = self.client.post("/api/auth/login", json={
            "email": self.test_email,
            "password": self.original_password
        })
        self.assertEqual(login_res.status_code, 401)

    def test_07_new_password_accepted_at_login(self):
        new_pwd = "BrandNewStrongPassword456@"
        login_res = self.client.post("/api/auth/login", json={
            "email": self.test_email,
            "password": new_pwd
        })
        self.assertEqual(login_res.status_code, 200)
        token_data = login_res.json()
        self.assertIn("access_token", token_data)
        self.new_token = token_data["access_token"]
        
        # Check /me with new token works
        me_res = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {self.new_token}"})
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.json()["email"], self.test_email)

    def test_08_old_token_rejected_after_change(self):
        # Initial token had token_version: 1, but user is now at token_version: 2
        res = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {self.initial_token}"})
        self.assertEqual(res.status_code, 401)
        self.assertIn("Session expired", res.json()["detail"])

if __name__ == "__main__":
    unittest.main()
