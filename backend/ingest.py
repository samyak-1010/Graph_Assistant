"""
SAP O2C Data Ingestion Module
Parses JSONL files and loads into SQLite database.
"""
import json
import sqlite3
import os
import glob

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sap-o2c-data")
DB_PATH = os.getenv(
    "O2C_DB_PATH",
    "/tmp/o2c.db" if os.getenv("VERCEL") else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "o2c.db")
)


def read_jsonl(directory):
    """Read all JSONL files in a directory and yield parsed records."""
    pattern = os.path.join(directory, "*.jsonl")
    for filepath in glob.glob(pattern):
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    yield json.loads(line)


def create_tables(conn):
    """Create all normalized tables."""
    cursor = conn.cursor()

    cursor.executescript("""
        CREATE TABLE IF NOT EXISTS sales_order_headers (
            salesOrder TEXT PRIMARY KEY,
            salesOrderType TEXT,
            salesOrganization TEXT,
            distributionChannel TEXT,
            organizationDivision TEXT,
            soldToParty TEXT,
            creationDate TEXT,
            totalNetAmount REAL,
            transactionCurrency TEXT,
            overallSDProcessStatus TEXT,
            overallDeliveryStatus TEXT,
            overallBillingStatus TEXT
        );

        CREATE TABLE IF NOT EXISTS sales_order_items (
            salesOrder TEXT,
            salesOrderItem TEXT,
            material TEXT,
            salesOrderItemText TEXT,
            requestedQuantity REAL,
            requestedQuantityUnit TEXT,
            netAmount REAL,
            transactionCurrency TEXT,
            materialGroup TEXT,
            plant TEXT,
            PRIMARY KEY (salesOrder, salesOrderItem)
        );

        CREATE TABLE IF NOT EXISTS delivery_headers (
            deliveryDocument TEXT PRIMARY KEY,
            deliveryDocumentType TEXT,
            shippingPoint TEXT,
            soldToParty TEXT,
            creationDate TEXT,
            deliveryDate TEXT,
            totalNetAmount REAL,
            overallSDProcessStatus TEXT
        );

        CREATE TABLE IF NOT EXISTS delivery_items (
            deliveryDocument TEXT,
            deliveryDocumentItem TEXT,
            material TEXT,
            materialGroup TEXT,
            plant TEXT,
            actualDeliveryQuantity REAL,
            deliveryQuantityUnit TEXT,
            referenceSdDocument TEXT,
            referenceSdDocumentItem TEXT,
            PRIMARY KEY (deliveryDocument, deliveryDocumentItem)
        );

        CREATE TABLE IF NOT EXISTS billing_headers (
            billingDocument TEXT PRIMARY KEY,
            billingDocumentType TEXT,
            salesOrganization TEXT,
            soldToParty TEXT,
            creationDate TEXT,
            totalNetAmount REAL,
            transactionCurrency TEXT,
            accountingDocument TEXT,
            isExportDelivery TEXT,
            overallSDProcessStatus TEXT
        );

        CREATE TABLE IF NOT EXISTS billing_items (
            billingDocument TEXT,
            billingDocumentItem TEXT,
            salesDocument TEXT,
            salesDocumentItem TEXT,
            material TEXT,
            netAmount REAL,
            transactionCurrency TEXT,
            quantity REAL,
            quantityUnit TEXT,
            referenceSdDocument TEXT,
            referenceSdDocumentItem TEXT,
            plant TEXT,
            PRIMARY KEY (billingDocument, billingDocumentItem)
        );

        CREATE TABLE IF NOT EXISTS billing_cancellations (
            billingDocument TEXT PRIMARY KEY,
            billingDocumentType TEXT,
            salesOrganization TEXT,
            soldToParty TEXT,
            creationDate TEXT,
            totalNetAmount REAL,
            transactionCurrency TEXT,
            cancelledBillingDocument TEXT,
            accountingDocument TEXT
        );

        CREATE TABLE IF NOT EXISTS business_partners (
            customer TEXT PRIMARY KEY,
            fullName TEXT
        );

        CREATE TABLE IF NOT EXISTS partner_addresses (
            businessPartner TEXT PRIMARY KEY,
            cityName TEXT,
            region TEXT,
            country TEXT,
            postalCode TEXT
        );

        CREATE TABLE IF NOT EXISTS products (
            product TEXT PRIMARY KEY,
            productType TEXT,
            productGroup TEXT
        );

        CREATE TABLE IF NOT EXISTS product_descriptions (
            product TEXT,
            language TEXT,
            productDescription TEXT,
            PRIMARY KEY (product, language)
        );

        CREATE TABLE IF NOT EXISTS plants (
            plant TEXT PRIMARY KEY,
            plantName TEXT,
            valuationArea TEXT,
            factoryCalendar TEXT,
            defaultPurchasingOrganization TEXT,
            salesOrganization TEXT
        );

        CREATE TABLE IF NOT EXISTS payments (
            companyCode TEXT,
            fiscalYear TEXT,
            accountingDocument TEXT,
            customer TEXT,
            amountInCompanyCodeCurrency REAL,
            companyCodeCurrency TEXT,
            documentDate TEXT,
            postingDate TEXT,
            accountingDocumentType TEXT,
            clearingAccountingDocument TEXT,
            clearingDate TEXT,
            isCleared INTEGER,
            PRIMARY KEY (companyCode, fiscalYear, accountingDocument)
        );

        CREATE TABLE IF NOT EXISTS journal_entries (
            companyCode TEXT,
            fiscalYear TEXT,
            accountingDocument TEXT,
            accountingDocumentItem TEXT,
            customer TEXT,
            amountInCompanyCodeCurrency REAL,
            companyCodeCurrency TEXT,
            documentDate TEXT,
            postingDate TEXT,
            accountingDocumentType TEXT,
            originalReferenceDocument TEXT,
            clearingAccountingDocument TEXT,
            clearingDate TEXT,
            isCleared INTEGER,
            PRIMARY KEY (companyCode, fiscalYear, accountingDocument, accountingDocumentItem)
        );
    """)
    conn.commit()


def safe_get(record, key, default=None):
    """Safely get a value from a record, returning default for empty strings."""
    val = record.get(key, default)
    if val == "" or val == "0" or val == "0.0":
        return default
    return val


def safe_float(val):
    """Safely convert to float."""
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def safe_int(val):
    """Safely convert to int (for boolean-like fields)."""
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


def ingest_sales_order_headers(conn):
    """Ingest sales order headers."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "sales_order_headers")):
        cursor.execute("""
            INSERT OR REPLACE INTO sales_order_headers VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            r.get("salesOrder"),
            r.get("salesOrderType"),
            r.get("salesOrganization"),
            r.get("distributionChannel"),
            r.get("organizationDivision"),
            r.get("soldToParty"),
            r.get("creationDate"),
            safe_float(r.get("totalNetAmount")),
            r.get("transactionCurrency"),
            r.get("overallSDProcessStatus"),
            r.get("overallDeliveryStatus"),
            r.get("overallBillingStatus"),
        ))
        count += 1
    conn.commit()
    return count


def ingest_sales_order_items(conn):
    """Ingest sales order items."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "sales_order_items")):
        cursor.execute("""
            INSERT OR REPLACE INTO sales_order_items VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (
            r.get("salesOrder"),
            r.get("salesOrderItem"),
            r.get("material"),
            r.get("salesOrderItemText"),
            safe_float(r.get("requestedQuantity")),
            r.get("requestedQuantityUnit"),
            safe_float(r.get("netAmount")),
            r.get("transactionCurrency"),
            r.get("materialGroup"),
            r.get("plant"),
        ))
        count += 1
    conn.commit()
    return count


def ingest_delivery_headers(conn):
    """Ingest outbound delivery headers."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "outbound_delivery_headers")):
        cursor.execute("""
            INSERT OR REPLACE INTO delivery_headers VALUES (?,?,?,?,?,?,?,?)
        """, (
            r.get("deliveryDocument"),
            r.get("deliveryDocumentType"),
            r.get("shippingPoint"),
            r.get("soldToParty"),
            r.get("creationDate"),
            r.get("deliveryDate"),
            safe_float(r.get("totalNetAmount")),
            r.get("overallSDProcessStatus"),
        ))
        count += 1
    conn.commit()
    return count


def ingest_delivery_items(conn):
    """Ingest outbound delivery items."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "outbound_delivery_items")):
        cursor.execute("""
            INSERT OR REPLACE INTO delivery_items VALUES (?,?,?,?,?,?,?,?,?)
        """, (
            r.get("deliveryDocument"),
            r.get("deliveryDocumentItem"),
            r.get("material"),
            r.get("materialGroup"),
            r.get("plant"),
            safe_float(r.get("actualDeliveryQuantity")),
            r.get("deliveryQuantityUnit"),
            r.get("referenceSdDocument"),
            r.get("referenceSdDocumentItem"),
        ))
        count += 1
    conn.commit()
    return count


def ingest_billing_headers(conn):
    """Ingest billing document headers."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "billing_document_headers")):
        cursor.execute("""
            INSERT OR REPLACE INTO billing_headers VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (
            r.get("billingDocument"),
            r.get("billingDocumentType"),
            r.get("salesOrganization"),
            r.get("soldToParty"),
            r.get("creationDate"),
            safe_float(r.get("totalNetAmount")),
            r.get("transactionCurrency"),
            r.get("accountingDocument"),
            r.get("isExportDelivery"),
            r.get("overallSDProcessStatus"),
        ))
        count += 1
    conn.commit()
    return count


def ingest_billing_items(conn):
    """Ingest billing document items."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "billing_document_items")):
        cursor.execute("""
            INSERT OR REPLACE INTO billing_items VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            r.get("billingDocument"),
            r.get("billingDocumentItem"),
            r.get("salesDocument"),
            r.get("salesDocumentItem"),
            r.get("material"),
            safe_float(r.get("netAmount")),
            r.get("transactionCurrency"),
            safe_float(r.get("quantity")),
            r.get("quantityUnit"),
            r.get("referenceSdDocument"),
            r.get("referenceSdDocumentItem"),
            r.get("plant"),
        ))
        count += 1
    conn.commit()
    return count


def ingest_billing_cancellations(conn):
    """Ingest billing document cancellations."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "billing_document_cancellations")):
        cursor.execute("""
            INSERT OR REPLACE INTO billing_cancellations VALUES (?,?,?,?,?,?,?,?,?)
        """, (
            r.get("billingDocument"),
            r.get("billingDocumentType"),
            r.get("salesOrganization"),
            r.get("soldToParty"),
            r.get("creationDate"),
            safe_float(r.get("totalNetAmount")),
            r.get("transactionCurrency"),
            r.get("cancelledBillingDocument"),
            r.get("accountingDocument"),
        ))
        count += 1
    conn.commit()
    return count


def ingest_business_partners(conn):
    """Ingest business partners."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "business_partners")):
        cursor.execute("""
            INSERT OR REPLACE INTO business_partners VALUES (?,?)
        """, (
            r.get("customer"),
            r.get("fullName"),
        ))
        count += 1
    conn.commit()
    return count


def ingest_partner_addresses(conn):
    """Ingest business partner addresses."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "business_partner_addresses")):
        cursor.execute("""
            INSERT OR REPLACE INTO partner_addresses VALUES (?,?,?,?,?)
        """, (
            r.get("businessPartner"),
            r.get("cityName"),
            r.get("region"),
            r.get("country"),
            r.get("postalCode"),
        ))
        count += 1
    conn.commit()
    return count


def ingest_products(conn):
    """Ingest products."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "products")):
        cursor.execute("""
            INSERT OR REPLACE INTO products VALUES (?,?,?)
        """, (
            r.get("product"),
            r.get("productType"),
            r.get("productGroup"),
        ))
        count += 1
    conn.commit()
    return count


def ingest_product_descriptions(conn):
    """Ingest product descriptions."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "product_descriptions")):
        cursor.execute("""
            INSERT OR REPLACE INTO product_descriptions VALUES (?,?,?)
        """, (
            r.get("product"),
            r.get("language"),
            r.get("productDescription"),
        ))
        count += 1
    conn.commit()
    return count


def ingest_plants(conn):
    """Ingest plants."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "plants")):
        cursor.execute("""
            INSERT OR REPLACE INTO plants VALUES (?,?,?,?,?,?)
        """, (
            r.get("plant"),
            r.get("plantName"),
            r.get("valuationArea"),
            r.get("factoryCalendar"),
            r.get("defaultPurchasingOrganization"),
            r.get("salesOrganization"),
        ))
        count += 1
    conn.commit()
    return count


def ingest_payments(conn):
    """Ingest payments accounts receivable."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "payments_accounts_receivable")):
        cursor.execute("""
            INSERT OR REPLACE INTO payments VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            r.get("companyCode"),
            r.get("fiscalYear"),
            r.get("accountingDocument"),
            r.get("customer"),
            safe_float(r.get("amountInCompanyCodeCurrency")),
            r.get("companyCodeCurrency"),
            r.get("documentDate"),
            r.get("postingDate"),
            r.get("accountingDocumentType"),
            r.get("clearingAccountingDocument"),
            r.get("clearingDate"),
            safe_int(r.get("isCleared")),
        ))
        count += 1
    conn.commit()
    return count


def ingest_journal_entries(conn):
    """Ingest journal entry items accounts receivable."""
    cursor = conn.cursor()
    count = 0
    for r in read_jsonl(os.path.join(DATA_DIR, "journal_entry_items_accounts_receivable")):
        cursor.execute("""
            INSERT OR REPLACE INTO journal_entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            r.get("companyCode"),
            r.get("fiscalYear"),
            r.get("accountingDocument"),
            r.get("accountingDocumentItem"),
            r.get("customer"),
            safe_float(r.get("amountInCompanyCodeCurrency")),
            r.get("companyCodeCurrency"),
            r.get("documentDate"),
            r.get("postingDate"),
            r.get("accountingDocumentType"),
            r.get("originalReferenceDocument"),
            r.get("clearingAccountingDocument"),
            r.get("clearingDate"),
            safe_int(r.get("isCleared")),
        ))
        count += 1
    conn.commit()
    return count


def ingest_all(db_path=None):
    """Run full ingestion pipeline."""
    if db_path is None:
        db_path = DB_PATH

    # Remove existing DB for clean rebuild
    if os.path.exists(db_path):
        os.remove(db_path)

    conn = sqlite3.connect(db_path)
    create_tables(conn)

    ingestors = [
        ("sales_order_headers", ingest_sales_order_headers),
        ("sales_order_items", ingest_sales_order_items),
        ("delivery_headers", ingest_delivery_headers),
        ("delivery_items", ingest_delivery_items),
        ("billing_headers", ingest_billing_headers),
        ("billing_items", ingest_billing_items),
        ("billing_cancellations", ingest_billing_cancellations),
        ("business_partners", ingest_business_partners),
        ("partner_addresses", ingest_partner_addresses),
        ("products", ingest_products),
        ("product_descriptions", ingest_product_descriptions),
        ("plants", ingest_plants),
        ("payments", ingest_payments),
        ("journal_entries", ingest_journal_entries),
    ]

    results = {}
    for name, func in ingestors:
        count = func(conn)
        results[name] = count
        print(f"  ✓ {name}: {count} records")

    conn.close()
    print(f"\nDatabase created at: {db_path}")
    return results


if __name__ == "__main__":
    print("Starting SAP O2C data ingestion...")
    results = ingest_all()
    total = sum(results.values())
    print(f"\nTotal records ingested: {total}")
