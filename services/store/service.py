from threading import BoundedSemaphore
from typing import Any

from fastapi import HTTPException
from pwdlib import PasswordHash

from services.store.repository import Repository
from shared.application import Credentials


class Accounts:
    def __init__(self, repository: Repository):
        self.repository = repository
        self.hasher = PasswordHash.recommended()
        self.hash_slots = BoundedSemaphore(2)
        self.dummy_hash = self.hasher.hash("non-user dummy password")

    def register(self, value: Credentials) -> dict[str, Any]:
        with self.hash_slots:
            password_hash = self.hasher.hash(value.password)
        user = self.repository.register(value.email, password_hash)
        return {"user": user, "token": self.repository.session(user["id"])}

    def login(self, value: Credentials) -> dict[str, Any]:
        user = self.repository.user_by_email(value.email)
        with self.hash_slots:
            valid = self.hasher.verify(value.password, user.password_hash if user else self.dummy_hash)
        if not valid or user is None:
            raise HTTPException(401, "Email or password is incorrect")
        return {"user": {"id": user.id, "email": user.email}, "token": self.repository.session(user.id)}
