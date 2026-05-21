from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import current_user, is_staff
from app.models import KnowledgeBaseArticle, User
from app.schemas import ArticleCreate, ArticleOut, ArticleUpdate
from app.services import log_audit, search_articles_for_user, transition_article, unique_slug

router = APIRouter(prefix="/api/kb", tags=["knowledge-base"])
public_router = APIRouter(prefix="/api/public/kb", tags=["public-knowledge-base"])


@public_router.get("", response_model=list[ArticleOut])
def public_search(q: str | None = None, db: Session = Depends(get_db)) -> list[KnowledgeBaseArticle]:
    return search_articles_for_user(db, None, q).limit(50).all()


@router.get("", response_model=list[ArticleOut])
def list_articles(q: str | None = None, status_filter: str | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[KnowledgeBaseArticle]:
    query = search_articles_for_user(db, user, q)
    if status_filter and is_staff(user):
        query = query.filter(KnowledgeBaseArticle.status == status_filter)
    return query.limit(100).all()


def get_article_by_identifier(db: Session, identifier: str) -> KnowledgeBaseArticle | None:
    if identifier.isdigit():
        return db.get(KnowledgeBaseArticle, int(identifier))
    return db.query(KnowledgeBaseArticle).filter(KnowledgeBaseArticle.slug == identifier).first()


@router.get("/{identifier}", response_model=ArticleOut)
def get_article(identifier: str, db: Session = Depends(get_db), user: User = Depends(current_user)) -> KnowledgeBaseArticle:
    article = get_article_by_identifier(db, identifier)
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if not is_staff(user) and (article.status != "published" or article.visibility != "public"):
        raise HTTPException(status_code=404, detail="Article not found")
    return article


@router.post("", response_model=ArticleOut, status_code=201)
def create_article(payload: ArticleCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> KnowledgeBaseArticle:
    if not is_staff(user):
        raise HTTPException(status_code=403, detail="Knowledge base authoring is staff-only")
    article = KnowledgeBaseArticle(
        title=payload.title.strip(),
        slug=unique_slug(db, payload.title),
        summary=payload.summary.strip(),
        body=payload.body.strip(),
        visibility=payload.visibility,
        status="draft",
        author_id=user.id,
    )
    db.add(article)
    db.flush()
    log_audit(db, actor=user, action="kb.create", entity_type="knowledge_base_article", entity_id=article.id, request=request)
    db.commit()
    db.refresh(article)
    return article


@router.patch("/{article_id}", response_model=ArticleOut)
def update_article(article_id: int, payload: ArticleUpdate, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> KnowledgeBaseArticle:
    if not is_staff(user):
        raise HTTPException(status_code=403, detail="Knowledge base editing is staff-only")
    article = db.get(KnowledgeBaseArticle, article_id)
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    if payload.title is not None:
        article.title = payload.title.strip()
        article.slug = unique_slug(db, article.title, current_id=article.id)
    if payload.summary is not None:
        article.summary = payload.summary.strip()
    if payload.body is not None:
        article.body = payload.body.strip()
    if payload.visibility is not None:
        article.visibility = payload.visibility
    if payload.status is not None:
        if payload.status == "published" and user.role not in {"support_admin", "team_lead"}:
            raise HTTPException(status_code=403, detail="Only leads and admins can publish articles")
        transition_article(article, payload.status, reviewer_id=user.id)
    log_audit(db, actor=user, action="kb.update", entity_type="knowledge_base_article", entity_id=article.id, request=request)
    db.commit()
    db.refresh(article)
    return article


@router.delete("/{article_id}")
def delete_article(article_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    if user.role != "support_admin":
        raise HTTPException(status_code=403, detail="Only admins can delete articles")
    article = db.get(KnowledgeBaseArticle, article_id)
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")
    log_audit(db, actor=user, action="kb.delete", entity_type="knowledge_base_article", entity_id=article.id, request=request)
    db.delete(article)
    db.commit()
    return {"ok": True}
