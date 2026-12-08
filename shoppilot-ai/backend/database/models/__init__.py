"""All database models — importable single namespace for Alembic metadata."""

from database.base import Base
from database.models.ai_config import (
    AgentConfig,
    AgentVersion,
    CustomTool,
    GuardrailPolicy,
    ModelConfig,
    PromptTemplate,
    PromptVersion,
    ProviderConfig,
    ProviderCredential,
    ToolConfig,
)
from database.models.identity import (
    Permission,
    Role,
    Session,
    User,
    role_permissions,
    user_roles,
)
from database.models.knowledge import (
    ApplicationLog,
    AuditLog,
    Document,
    DocumentChunk,
    EvaluationDataset,
    EvaluationResult,
    EvaluationRun,
    KnowledgeCollection,
)
from database.models.operations import (
    Conversation,
    ConversationMessage,
    ConversationSummary,
    CustomerFeedback,
    SupportTicket,
    ToolExecution,
)
from database.models.tenancy import Store, StoreIntegration, Tenant

__all__ = [
    "AgentConfig",
    "CustomTool",
    "ToolConfig",
    "AgentVersion",
    "ApplicationLog",
    "AuditLog",
    "Base",
    "Conversation",
    "ConversationMessage",
    "ConversationSummary",
    "CustomerFeedback",
    "Document",
    "DocumentChunk",
    "EvaluationDataset",
    "EvaluationResult",
    "EvaluationRun",
    "GuardrailPolicy",
    "KnowledgeCollection",
    "ModelConfig",
    "Permission",
    "PromptTemplate",
    "PromptVersion",
    "ProviderConfig",
    "ProviderCredential",
    "Role",
    "Session",
    "Store",
    "StoreIntegration",
    "SupportTicket",
    "ToolExecution",
    "Tenant",
    "User",
    "role_permissions",
    "user_roles",
]
