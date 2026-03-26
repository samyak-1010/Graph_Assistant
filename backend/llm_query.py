"""
LLM Query Pipeline
Handles natural language → SQL → execution → natural language response.
Uses Google Gemini free tier.
"""
import os
import re
import sqlite3
import json
from typing import Optional, Tuple, Dict, Any
from dotenv import load_dotenv

load_dotenv()

DB_PATH = os.getenv(
    "O2C_DB_PATH",
    "/tmp/o2c.db" if os.getenv("VERCEL") else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "o2c.db")
)

# Lazy-loaded Gemini model
_model = None


def get_model():
    """Get or create Gemini model instance."""
    global _model
    if _model is None:
        import google.generativeai as genai
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY environment variable is not set")
        genai.configure(api_key=api_key)
        _model = genai.GenerativeModel("gemini-2.0-flash")
    return _model


DB_SCHEMA = """
DATABASE SCHEMA:

TABLE sales_order_headers:
  salesOrder TEXT (PK) -- Sales order number
  salesOrderType TEXT -- e.g., 'OR' for standard order
  salesOrganization TEXT -- e.g., '1710'
  distributionChannel TEXT
  organizationDivision TEXT
  soldToParty TEXT -- FK to business_partners.customer
  creationDate TEXT -- format: YYYY-MM-DD
  totalNetAmount REAL
  transactionCurrency TEXT -- e.g., 'USD', 'EUR'
  overallSDProcessStatus TEXT -- 'A' = not yet processed, 'B' = partially, 'C' = complete
  overallDeliveryStatus TEXT -- Same codes as above
  overallBillingStatus TEXT -- Same codes as above

TABLE sales_order_items:
  salesOrder TEXT (FK -> sales_order_headers)
  salesOrderItem TEXT
  material TEXT (FK -> products.product)
  salesOrderItemText TEXT
  requestedQuantity REAL
  requestedQuantityUnit TEXT
  netAmount REAL
  transactionCurrency TEXT
  materialGroup TEXT
  plant TEXT (FK -> plants.plant)
  PRIMARY KEY (salesOrder, salesOrderItem)

TABLE delivery_headers:
  deliveryDocument TEXT (PK)
  deliveryDocumentType TEXT
  shippingPoint TEXT
  soldToParty TEXT (FK -> business_partners.customer)
  creationDate TEXT
  deliveryDate TEXT
  totalNetAmount REAL
  overallSDProcessStatus TEXT

TABLE delivery_items:
  deliveryDocument TEXT (FK -> delivery_headers)
  deliveryDocumentItem TEXT
  material TEXT (FK -> products.product)
  materialGroup TEXT
  plant TEXT (FK -> plants.plant)
  actualDeliveryQuantity REAL
  deliveryQuantityUnit TEXT
  referenceSdDocument TEXT -- FK -> sales_order_headers.salesOrder (links delivery to sales order)
  referenceSdDocumentItem TEXT
  PRIMARY KEY (deliveryDocument, deliveryDocumentItem)

TABLE billing_headers:
  billingDocument TEXT (PK)
  billingDocumentType TEXT
  salesOrganization TEXT
  soldToParty TEXT (FK -> business_partners.customer)
  creationDate TEXT
  totalNetAmount REAL
  transactionCurrency TEXT
  accountingDocument TEXT
  isExportDelivery TEXT
  overallSDProcessStatus TEXT

TABLE billing_items:
  billingDocument TEXT (FK -> billing_headers)
  billingDocumentItem TEXT
  salesDocument TEXT -- FK -> sales_order_headers.salesOrder
  salesDocumentItem TEXT
  material TEXT (FK -> products.product)
  netAmount REAL
  transactionCurrency TEXT
  quantity REAL
  quantityUnit TEXT
  referenceSdDocument TEXT -- FK -> delivery_headers.deliveryDocument (links billing to delivery)
  referenceSdDocumentItem TEXT
  plant TEXT
  PRIMARY KEY (billingDocument, billingDocumentItem)

TABLE billing_cancellations:
  billingDocument TEXT (PK) -- The cancellation document
  billingDocumentType TEXT
  salesOrganization TEXT
  soldToParty TEXT
  creationDate TEXT
  totalNetAmount REAL
  transactionCurrency TEXT
  cancelledBillingDocument TEXT -- The original billing document that was cancelled
  accountingDocument TEXT

TABLE business_partners:
  customer TEXT (PK)
  fullName TEXT

TABLE partner_addresses:
  businessPartner TEXT (PK) -- Same as customer ID
  cityName TEXT
  region TEXT
  country TEXT
  postalCode TEXT

TABLE products:
  product TEXT (PK) -- Material/product number
  productType TEXT
  productGroup TEXT

TABLE product_descriptions:
  product TEXT (FK -> products.product)
  language TEXT -- e.g., 'EN', 'DE'
  productDescription TEXT
  PRIMARY KEY (product, language)

TABLE plants:
  plant TEXT (PK)
  plantName TEXT
  valuationArea TEXT
  factoryCalendar TEXT
  defaultPurchasingOrganization TEXT
  salesOrganization TEXT

TABLE payments:
  companyCode TEXT
  fiscalYear TEXT
  accountingDocument TEXT
  customer TEXT (FK -> business_partners.customer)
  amountInCompanyCodeCurrency REAL
  companyCodeCurrency TEXT
  documentDate TEXT
  postingDate TEXT
  accountingDocumentType TEXT
  clearingAccountingDocument TEXT
  clearingDate TEXT
  isCleared INTEGER -- 1 = cleared, 0 = open
  PRIMARY KEY (companyCode, fiscalYear, accountingDocument)

TABLE journal_entries:
  companyCode TEXT
  fiscalYear TEXT
  accountingDocument TEXT
  accountingDocumentItem TEXT
  customer TEXT (FK -> business_partners.customer)
  amountInCompanyCodeCurrency REAL
  companyCodeCurrency TEXT
  documentDate TEXT
  postingDate TEXT
  accountingDocumentType TEXT
  originalReferenceDocument TEXT -- Links to billing_headers.billingDocument
  clearingAccountingDocument TEXT
  clearingDate TEXT
  isCleared INTEGER
  PRIMARY KEY (companyCode, fiscalYear, accountingDocument, accountingDocumentItem)

KEY RELATIONSHIPS (Order-to-Cash Flow):
  Sales Order -> Delivery: delivery_items.referenceSdDocument = sales_order_headers.salesOrder
  Delivery -> Billing: billing_items.referenceSdDocument = delivery_headers.deliveryDocument
  Billing -> Payment: journal_entries.originalReferenceDocument = billing_headers.billingDocument
  All entities -> Customer: via soldToParty or customer fields
  Items -> Products: via material field
  Items -> Plants: via plant field
"""

SYSTEM_PROMPT = f"""You are a data analyst for an SAP Order-to-Cash (O2C) system. You answer questions ONLY about data in the provided database.

{DB_SCHEMA}

RULES:
1. Generate ONLY SQLite-compatible SELECT statements. Never use DROP, DELETE, INSERT, UPDATE, ALTER, CREATE, or any DDL/DML.
2. Reference ONLY tables and columns that exist in the schema above.
3. Use proper JOINs to connect related tables.
4. Always LIMIT results to at most 50 rows unless the user specifically asks for more.
5. For product names, JOIN with product_descriptions WHERE language='EN'.
6. For customer names, JOIN with business_partners.

RESPONSE FORMAT:
You must respond in valid JSON with exactly this structure:
{{
  "is_relevant": true,
  "sql": "SELECT ...",
  "explanation": "Brief explanation of what the query does"
}}

If the question is NOT related to the O2C dataset (e.g., general knowledge, creative writing, opinions, coding help), respond with:
{{
  "is_relevant": false,
  "sql": null,
  "explanation": "This system is designed to answer questions related to the SAP Order-to-Cash dataset only. I can help with queries about sales orders, deliveries, billing documents, payments, customers, products, and plants."
}}
"""


OFF_TOPIC_KEYWORDS = {
    "weather", "recipe", "poem", "story", "joke", "sports", "movie", "politics",
    "programming", "python", "javascript", "travel", "stock", "crypto", "music"
}

DOMAIN_KEYWORDS = {
    "sales", "order", "delivery", "billing", "invoice", "payment", "customer",
    "product", "plant", "journal", "accounting", "sap", "o2c", "business partner"
}

OUT_OF_SCOPE_MESSAGE = (
    "This system is designed to answer questions related to the SAP Order-to-Cash "
    "dataset only. I can help with queries about sales orders, deliveries, billing "
    "documents, payments, customers, products, and plants."
)


def is_domain_query(query: str) -> bool:
    """Lightweight topical guardrail before touching the model."""
    q = query.lower().strip()
    if not q:
        return False
    has_domain = any(term in q for term in DOMAIN_KEYWORDS)
    has_off_topic = any(term in q for term in OFF_TOPIC_KEYWORDS)
    if has_off_topic and not has_domain:
        return False
    return has_domain or bool(re.search(r"\b\d{6,}\b", q))


def parse_model_json(raw_text: str) -> Optional[Dict[str, Any]]:
    """Parse JSON response from model, handling markdown wrappers."""
    text = raw_text.strip()
    if "```json" in text:
        text = text.split("```json", 1)[1].split("```", 1)[0].strip()
    elif "```" in text:
        text = text.split("```", 1)[1].split("```", 1)[0].strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                return None
    return None


def template_query(user_query: str) -> Tuple[Optional[str], Optional[str]]:
    """Handle common assignment queries deterministically."""
    q = user_query.lower()

    if "highest" in q and "billing" in q and "product" in q:
        sql = """
            SELECT
                bi.material AS productId,
                COALESCE(pd.productDescription, bi.material) AS productName,
                COUNT(DISTINCT bi.billingDocument) AS billingDocumentCount
            FROM billing_items bi
            LEFT JOIN product_descriptions pd
                ON pd.product = bi.material AND pd.language = 'EN'
            GROUP BY bi.material, pd.productDescription
            ORDER BY billingDocumentCount DESC
            LIMIT 10
        """.strip()
        return sql, "Top products by number of distinct billing documents"

    if "trace" in q and "billing" in q:
        doc_match = re.search(r"\b\d{6,}\b", user_query)
        if not doc_match:
            return None, "Please include a billing document ID to trace the flow."
        doc_id = doc_match.group(0)
        sql = f"""
            SELECT
                bh.billingDocument,
                bi.salesDocument AS salesOrder,
                bi.referenceSdDocument AS deliveryDocument,
                je.accountingDocument AS journalEntry,
                bh.creationDate AS billingDate,
                je.postingDate AS journalPostingDate
            FROM billing_headers bh
            LEFT JOIN billing_items bi ON bi.billingDocument = bh.billingDocument
            LEFT JOIN journal_entries je ON je.originalReferenceDocument = bh.billingDocument
            WHERE bh.billingDocument = '{doc_id}'
            LIMIT 50
        """.strip()
        return sql, f"Trace flow for billing document {doc_id}"

    if "broken" in q or ("incomplete" in q and "flow" in q):
        sql = """
            WITH delivered AS (
                SELECT DISTINCT referenceSdDocument AS salesOrder
                FROM delivery_items
                WHERE referenceSdDocument IS NOT NULL AND referenceSdDocument != ''
            ),
            billed AS (
                SELECT DISTINCT salesDocument AS salesOrder
                FROM billing_items
                WHERE salesDocument IS NOT NULL AND salesDocument != ''
            )
            SELECT
                so.salesOrder,
                CASE
                    WHEN d.salesOrder IS NULL THEN 'Order without delivery'
                    WHEN b.salesOrder IS NULL THEN 'Delivered but not billed'
                    ELSE 'Complete'
                END AS flowStatus,
                so.overallDeliveryStatus,
                so.overallBillingStatus
            FROM sales_order_headers so
            LEFT JOIN delivered d ON d.salesOrder = so.salesOrder
            LEFT JOIN billed b ON b.salesOrder = so.salesOrder
            WHERE d.salesOrder IS NULL OR b.salesOrder IS NULL
            ORDER BY so.salesOrder
            LIMIT 50
        """.strip()
        return sql, "Sales orders with potentially broken O2C flow"

    return None, None


def validate_sql(sql):
    """Validate that SQL is safe (SELECT-only)."""
    if not sql:
        return False, "No SQL generated"

    sql_upper = sql.upper().strip()

    # Must start with SELECT or WITH (for CTEs)
    if not (sql_upper.startswith("SELECT") or sql_upper.startswith("WITH")):
        return False, "Only SELECT queries are allowed"

    # Block dangerous keywords
    dangerous = ["DROP", "DELETE", "INSERT", "UPDATE", "ALTER", "CREATE", "EXEC", "EXECUTE",
                 "GRANT", "REVOKE", "TRUNCATE", "MERGE"]
    for kw in dangerous:
        # Match as whole word to avoid false positives
        if re.search(r'\b' + kw + r'\b', sql_upper):
            return False, f"Forbidden keyword: {kw}"

    return True, "OK"


def execute_sql(sql, db_path=None):
    """Execute SQL query and return results."""
    if db_path is None:
        db_path = DB_PATH

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        cursor = conn.execute(sql)
        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        rows = [dict(row) for row in cursor.fetchall()]
        return {"columns": columns, "rows": rows, "rowCount": len(rows)}
    except Exception as e:
        return {"error": str(e), "columns": [], "rows": [], "rowCount": 0}
    finally:
        conn.close()


def format_response(query, sql, results, explanation):
    """Use LLM to format results into a natural language response."""
    model = get_model()

    # Truncate large results for context
    display_rows = results["rows"][:20]
    result_text = json.dumps(display_rows, indent=2, default=str)

    prompt = f"""Based on the user's question and the query results below, provide a clear, concise natural language answer.
Ground your answer ONLY in the data provided. Include specific numbers, names, and values from the results.
If the results are empty, say "No matching data was found."

User Question: {query}
SQL Query: {sql}
Results ({results['rowCount']} rows total, showing first {len(display_rows)}):
{result_text}

Provide a clear, well-formatted answer. Use bullet points or numbered lists for multiple items.
Do NOT include any SQL in your response. Just the natural language answer."""

    response = model.generate_content(prompt)
    return response.text


def format_response_fallback(query: str, sql: str, results: dict, explanation: str) -> str:
    """Deterministic formatter for environments without an LLM key."""
    if results.get("rowCount", 0) == 0:
        return "No matching data was found for your query."

    rows = results.get("rows", [])
    preview = rows[:5]
    lines = [
        f"Found {results['rowCount']} matching rows.",
    ]
    if explanation:
        lines.append(f"Interpretation: {explanation}.")

    for idx, row in enumerate(preview, start=1):
        formatted = ", ".join(f"{k}={v}" for k, v in row.items())
        lines.append(f"{idx}. {formatted}")

    if results["rowCount"] > len(preview):
        lines.append("Showing first 5 rows only.")

    return "\n".join(lines)


async def process_query(user_query, db_path=None):
    """Full pipeline: NL query → SQL → execute → NL response."""
    if db_path is None:
        db_path = DB_PATH

    try:
        if not is_domain_query(user_query):
            return {
                "answer": OUT_OF_SCOPE_MESSAGE,
                "sql": None,
                "is_relevant": False,
            }

        sql, explanation = template_query(user_query)

        model = None
        if sql is None:
            try:
                model = get_model()
            except Exception:
                return {
                    "answer": (
                        "No template matched this query and no Gemini API key is configured. "
                        "Set GEMINI_API_KEY in your environment to enable fully dynamic NL-to-SQL."
                    ),
                    "sql": None,
                    "error": "GEMINI_API_KEY environment variable is not set",
                    "is_relevant": True,
                }

            # Step 1: Generate SQL from natural language
            response = model.generate_content(
                [SYSTEM_PROMPT, f"User Question: {user_query}"]
            )

            parsed = parse_model_json(response.text)
            if parsed is None:
                return {
                    "answer": "I had trouble processing your question. Please try rephrasing it.",
                    "sql": None,
                    "error": "Failed to parse LLM response",
                    "is_relevant": True,
                }

            # Step 2: Check relevance
            if not parsed.get("is_relevant", True):
                return {
                    "answer": parsed.get("explanation", OUT_OF_SCOPE_MESSAGE),
                    "sql": None,
                    "is_relevant": False,
                }

            sql = parsed.get("sql", "")
            explanation = parsed.get("explanation", "")

        # Step 3: Validate SQL
        is_valid, validation_msg = validate_sql(sql)
        if not is_valid:
            return {
                "answer": f"I generated an unsafe query and blocked it for safety. Please try a different question.",
                "sql": sql,
                "error": validation_msg,
                "is_relevant": True,
            }

        # Step 4: Execute SQL
        results = execute_sql(sql, db_path)

        if "error" in results and results["error"]:
            # Try to self-correct once
            if model is None:
                return {
                    "answer": f"I encountered a database error while trying to answer your question. Error: {results['error']}",
                    "sql": sql,
                    "error": results["error"],
                    "is_relevant": True,
                }

            retry_prompt = f"""The previous SQL query failed with error: {results['error']}
Original question: {user_query}
Failed SQL: {sql}

Please generate a corrected SQL query. Respond in the same JSON format."""

            retry_response = model.generate_content(
                [SYSTEM_PROMPT, retry_prompt]
            )
            retry_parsed = parse_model_json(retry_response.text)
            try:
                if retry_parsed is None:
                    raise ValueError("Could not parse retry response")
                sql = retry_parsed.get("sql", sql)
                is_valid, _ = validate_sql(sql)
                if is_valid:
                    results = execute_sql(sql, db_path)
            except (json.JSONDecodeError, KeyError):
                pass

            if "error" in results and results["error"]:
                return {
                    "answer": f"I encountered a database error while trying to answer your question. Error: {results['error']}",
                    "sql": sql,
                    "error": results["error"],
                    "is_relevant": True,
                }

        # Step 5: Format response
        if results["rowCount"] == 0:
            answer = "No matching data was found for your query."
        else:
            if model is not None:
                answer = format_response(user_query, sql, results, explanation)
            else:
                try:
                    answer = format_response(user_query, sql, results, explanation)
                except Exception:
                    answer = format_response_fallback(user_query, sql, results, explanation)

        return {
            "answer": answer,
            "sql": sql,
            "data": results["rows"][:50],
            "rowCount": results["rowCount"],
            "is_relevant": True,
        }

    except Exception as e:
        return {
            "answer": f"An error occurred: {str(e)}",
            "sql": None,
            "error": str(e),
            "is_relevant": True,
        }
