"""Shared SQLAlchemy registry for all booking models."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
