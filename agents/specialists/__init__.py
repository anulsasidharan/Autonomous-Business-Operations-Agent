from agents.specialists.calendar_agent import CalendarAgent
from agents.specialists.crm_agent import CRMAgent
from agents.specialists.document_agent import DocumentAgent
from agents.specialists.email_agent import EmailAgent
from agents.specialists.follow_up_agent import FollowUpAgent
from agents.specialists.knowledge_agent import KnowledgeAgent
from agents.specialists.research_agent import ResearchAgent
from agents.specialists.supervisor import SupervisorAgent

ALL_AGENTS = [
    SupervisorAgent,
    EmailAgent,
    ResearchAgent,
    CRMAgent,
    KnowledgeAgent,
    CalendarAgent,
    DocumentAgent,
    FollowUpAgent,
]

__all__ = [
    "ALL_AGENTS",
    "CRMAgent",
    "CalendarAgent",
    "DocumentAgent",
    "EmailAgent",
    "FollowUpAgent",
    "KnowledgeAgent",
    "ResearchAgent",
    "SupervisorAgent",
]
