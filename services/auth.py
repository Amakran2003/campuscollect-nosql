"""JWT minimal pour la demonstration locale du projet."""
import json
import os
from functools import wraps

import jwt
from flask import g, jsonify, request


SECRET = os.getenv("JWT_SECRET", "campuscollect-dev-secret-change-me")
ALGORITHM = "HS256"
DEFAULT_USERS = {
    "etudiant-demo": {"password": "etudiant", "role": "etudiant"},
    "vendeur-demo": {"password": "vendeur", "role": "vendeur"},
    "admin-demo": {"password": "admin", "role": "administrateur"},
}


def users():
    configured = os.getenv("AUTH_USERS")
    return json.loads(configured) if configured else DEFAULT_USERS


def issue_token(user_id, role):
    return jwt.encode({"sub": user_id, "role": role}, SECRET, algorithm=ALGORITHM)


def current_user():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    try:
        return jwt.decode(header[7:], SECRET, algorithms=[ALGORITHM])
    except jwt.InvalidTokenError:
        return None


def require_auth(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            claims = current_user()
            if claims is None:
                return jsonify(error="Authentification JWT requise"), 401
            if roles and claims.get("role") not in roles:
                return jsonify(error="Role insuffisant"), 403
            g.user = claims
            return view(*args, **kwargs)
        return wrapped
    return decorator
