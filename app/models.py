"""ORM tables: users, projects, generated_files, downloads."""
from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(190), unique=True, nullable=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    projects = relationship("Project", back_populates="owner")


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    length_mm: Mapped[float] = mapped_column(Float, default=30000)
    breadth_mm: Mapped[float] = mapped_column(Float, default=18000)
    floors: Mapped[int] = mapped_column(Integer, default=6)
    dimensions_json: Mapped[str] = mapped_column(Text, default="{}")
    plan_image: Mapped[str | None] = mapped_column(String(400), nullable=True)
    reference_image: Mapped[str | None] = mapped_column(String(400), nullable=True)
    detection_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="created")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    owner = relationship("User", back_populates="projects")
    files = relationship("GeneratedFile", back_populates="project", cascade="all, delete-orphan")

    @property
    def dimensions(self) -> dict:
        try:
            return json.loads(self.dimensions_json or "{}")
        except ValueError:
            return {}


class GeneratedFile(Base):
    __tablename__ = "generated_files"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)       # dxf, obj, stl, glb, image, report, zip, json
    label: Mapped[str] = mapped_column(String(120))
    filename: Mapped[str] = mapped_column(String(190))
    rel_path: Mapped[str] = mapped_column(String(400))
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    project = relationship("Project", back_populates="files")


class Download(Base):
    __tablename__ = "downloads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    file_id: Mapped[int | None] = mapped_column(ForeignKey("generated_files.id"), nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    filename: Mapped[str] = mapped_column(String(190))
    client_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    downloaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
