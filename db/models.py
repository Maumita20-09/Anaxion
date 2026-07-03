import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from db.database import Base


class Session(Base):
    __tablename__ = "sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    original_prompt = Column(Text, nullable=False)
    protected_prompt = Column(Text, nullable=True)
    raw_response = Column(Text, nullable=True)
    final_response = Column(Text, nullable=True)
    entity_count = Column(Integer, default=0)
    token_count = Column(Integer, default=0)
    status = Column(String(50), default="processing")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    token_maps = relationship("TokenMap", back_populates="session", cascade="all, delete-orphan")
    audit_logs = relationship("AuditLog", back_populates="session", cascade="all, delete-orphan")
    feedbacks = relationship("Feedback", back_populates="session", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "original_prompt": self.original_prompt,
            "protected_prompt": self.protected_prompt,
            "raw_response": self.raw_response,
            "final_response": self.final_response,
            "entity_count": self.entity_count,
            "token_count": self.token_count,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class TokenMap(Base):
    __tablename__ = "token_maps"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    token = Column(String(100), nullable=False)
    original_value = Column(Text, nullable=False)
    entity_type = Column(String(50), nullable=False)
    detection_layer = Column(String(50), default="unknown")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    session = relationship("Session", back_populates="token_maps")

    def to_dict(self):
        return {
            "id": self.id,
            "session_id": self.session_id,
            "token": self.token,
            "original_value": self.original_value,
            "entity_type": self.entity_type,
            "detection_layer": self.detection_layer,
        }


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=True)
    event_type = Column(String(100), nullable=False)
    payload = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    session = relationship("Session", back_populates="audit_logs")

    def to_dict(self):
        return {
            "id": self.id,
            "session_id": self.session_id,
            "event_type": self.event_type,
            "payload": self.payload,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Feedback(Base):
    __tablename__ = "feedbacks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    feedback_type = Column(String(50), nullable=False)  # "correct" or "missed"
    missed_text = Column(Text, nullable=True)
    entity_type = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    session = relationship("Session", back_populates="feedbacks")

    def to_dict(self):
        return {
            "id": self.id,
            "session_id": self.session_id,
            "feedback_type": self.feedback_type,
            "missed_text": self.missed_text,
            "entity_type": self.entity_type,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
