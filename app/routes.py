import logging

from flask import Blueprint, g, jsonify, request
from ptp_shared_lib.auth import require_firebase_auth

# Create blueprint
main_bp = Blueprint("main", __name__)

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@main_bp.route("/health", methods=["GET"])
def health_check():
    """Health check endpoint"""
    return jsonify({"status": "healthy", "message": "API is running"}), 200


@main_bp.route("/hello", methods=["GET"])
def hello():
    """Simple hello endpoint"""
    name = request.args.get("name", "World")
    return jsonify({"message": f"Hello, {name}!", "status": "success"}), 200


# Authenticated routes. require_firebase_auth() verifies the Firebase ID token
# in "Authorization: Bearer <token>" (signature, expiry, and a project listed in
# FIREBASE_AUTH_PROJECTS) and puts an AuthContext on g.auth_context. A bad or
# missing token gets a JSON 401. Don't decode tokens yourself.
@main_bp.route("/me", methods=["GET"])
@require_firebase_auth()
def me():
    """Who the caller is. account_id is the tenant to scope every query to."""
    ctx = g.auth_context
    return (
        jsonify(
            {
                "account_id": ctx.account_id,
                "uid": ctx.uid,
                "email": ctx.email,
                "act_as": ctx.act_as,
            }
        ),
        200,
    )


@main_bp.route("/notes", methods=["POST"])
@require_firebase_auth()
def create_note():
    """Example write. Writes return 403 for a read-only act-as session.

    Use ctx.author for created_by / updated_by fields ("admin@x (act-as)"
    when an admin acts as the customer) and ctx.audit_fields() in logs.
    """
    ctx = g.auth_context
    data = request.get_json(silent=True) or {}
    if not data.get("text"):
        return jsonify({"error": "text is required"}), 400
    note = {
        "account_id": ctx.account_id,
        "text": data["text"],
        "created_by": ctx.author,
    }
    logger.info("note created", extra=ctx.audit_fields())
    return jsonify(note), 201


@main_bp.app_errorhandler(404)
def not_found(error):
    return jsonify({"error": "Endpoint not found"}), 404


@main_bp.app_errorhandler(500)
def internal_error(error):
    return jsonify({"error": "Internal server error"}), 500
