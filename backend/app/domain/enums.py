"""
Domain enums for the ERP AI Copilot pipeline.
Defines all enumerations used across the 5-stage pipeline:
Understanding -> Decision -> Query Builder -> Executor -> Response Generator

These enums are the contract between all pipeline stages.
"""

from enum import Enum


class IntentType(str, Enum):
    """
    User intent classification.
    Represents WHAT the user wants to do.
    """
    CONVERSATION = "conversation"
    COUNT = "count"
    SUM = "sum"
    LIST = "list"
    DETAIL = "detail"
    SEARCH = "search"
    METADATA = "metadata"
    UNKNOWN = "unknown"


class EntityType(str, Enum):
    """
    Business entity the user is asking about.
    Represents WHICH domain object is targeted.
    """
    CLIENT = "client"
    INVOICE = "invoice"
    SUPPLIER = "supplier"
    PRODUCT = "product"
    PURCHASE_ORDER = "purchase_order"
    SALES_ORDER = "sales_order"
    STOCK = "stock"
    # Nouveaux domaines Sage X3 (WSCONT / STOJOU / paiements)
    CONTRACT = "contract"
    STOCK_MOVEMENT = "stock_movement"
    PAYMENT = "payment"
    DOCUMENTATION = "documentation"
    UNKNOWN = "unknown"


class SourceType(str, Enum):
    """
    Data source decision.
    Represents WHERE to fetch the data from.
    """
    SQL = "sql"
    SOAP = "soap"
    RAG = "rag"
    NONE = "none"      # For conversation intents


class AggregationType(str, Enum):
    """
    Aggregation function for SQL queries.
    """
    SUM = "sum"
    COUNT = "count"
    AVG = "avg"
    MIN = "min"
    MAX = "max"


class SortOrder(str, Enum):
    """
    Sort direction for list queries.
    """
    ASC = "asc"
    DESC = "desc"


class InvoiceType(str, Enum):
    """
    Invoice type for SOAP calls.
    Maps to Sage X3 public names (WSSIH / WSPIH).
    """
    CLIENT = "client"
    SUPPLIER = "supplier"
    SALE = "sale"
    PURCHASE = "purchase"
