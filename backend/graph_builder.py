"""
Graph Builder Module
Constructs a NetworkX graph from SQL data and provides query/serialization methods.
"""
import sqlite3
import networkx as nx
import os

DB_PATH = os.getenv(
    "O2C_DB_PATH",
    "/tmp/o2c.db" if os.getenv("VERCEL") else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "o2c.db")
)


def get_db(db_path=None):
    """Get a SQLite connection."""
    if db_path is None:
        db_path = DB_PATH
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def build_graph(db_path=None):
    """Build the full NetworkX graph from SQLite data."""
    conn = get_db(db_path)
    G = nx.DiGraph()

    # --- Add Customer nodes ---
    for row in conn.execute("SELECT customer, fullName FROM business_partners"):
        G.add_node(f"Customer:{row['customer']}", **{
            "type": "Customer",
            "id": row["customer"],
            "label": row["fullName"] or f"Customer {row['customer']}",
            "fullName": row["fullName"],
        })

    # --- Add Product nodes ---
    for row in conn.execute("""
        SELECT p.product, p.productType, p.productGroup, 
               pd.productDescription
        FROM products p
        LEFT JOIN product_descriptions pd ON p.product = pd.product AND pd.language = 'EN'
    """):
        G.add_node(f"Product:{row['product']}", **{
            "type": "Product",
            "id": row["product"],
            "label": row["productDescription"] or f"Product {row['product']}",
            "productType": row["productType"],
            "productGroup": row["productGroup"],
            "description": row["productDescription"],
        })

    # --- Add Plant nodes ---
    for row in conn.execute("SELECT * FROM plants"):
        G.add_node(f"Plant:{row['plant']}", **{
            "type": "Plant",
            "id": row["plant"],
            "label": row["plantName"] or f"Plant {row['plant']}",
            "plantName": row["plantName"],
            "salesOrganization": row["salesOrganization"],
        })

    # --- Add SalesOrder nodes ---
    for row in conn.execute("SELECT * FROM sales_order_headers"):
        G.add_node(f"SalesOrder:{row['salesOrder']}", **{
            "type": "SalesOrder",
            "id": row["salesOrder"],
            "label": f"SO {row['salesOrder']}",
            "creationDate": row["creationDate"],
            "totalNetAmount": row["totalNetAmount"],
            "currency": row["transactionCurrency"],
            "status": row["overallSDProcessStatus"],
            "deliveryStatus": row["overallDeliveryStatus"],
            "billingStatus": row["overallBillingStatus"],
        })
        # Edge: SalesOrder -> Customer (SOLD_TO)
        if row["soldToParty"] and row["soldToParty"] != "0":
            cust_id = f"Customer:{row['soldToParty']}"
            if G.has_node(cust_id):
                G.add_edge(f"SalesOrder:{row['salesOrder']}", cust_id,
                           relationship="SOLD_TO")

    # --- Add SalesOrderItem edges ---
    for row in conn.execute("SELECT * FROM sales_order_items"):
        so_id = f"SalesOrder:{row['salesOrder']}"
        # Edge: SalesOrderItem -> Product (CONTAINS_PRODUCT)
        if row["material"] and row["material"] != "":
            prod_id = f"Product:{row['material']}"
            if G.has_node(so_id) and G.has_node(prod_id):
                G.add_edge(so_id, prod_id,
                           relationship="CONTAINS_PRODUCT",
                           item=row["salesOrderItem"],
                           quantity=row["requestedQuantity"],
                           netAmount=row["netAmount"])
        # Edge: SalesOrderItem -> Plant
        if row["plant"] and row["plant"] != "":
            plant_id = f"Plant:{row['plant']}"
            if G.has_node(so_id) and G.has_node(plant_id):
                G.add_edge(so_id, plant_id,
                           relationship="ORDERED_FROM_PLANT",
                           item=row["salesOrderItem"])

    # --- Add Delivery nodes ---
    for row in conn.execute("SELECT * FROM delivery_headers"):
        G.add_node(f"Delivery:{row['deliveryDocument']}", **{
            "type": "Delivery",
            "id": row["deliveryDocument"],
            "label": f"DL {row['deliveryDocument']}",
            "creationDate": row["creationDate"],
            "deliveryDate": row["deliveryDate"],
            "shippingPoint": row["shippingPoint"],
            "status": row["overallSDProcessStatus"],
        })
        # Edge: Delivery -> Customer
        if row["soldToParty"] and row["soldToParty"] != "0":
            cust_id = f"Customer:{row['soldToParty']}"
            if G.has_node(cust_id):
                G.add_edge(f"Delivery:{row['deliveryDocument']}", cust_id,
                           relationship="DELIVERED_TO")

    # --- Add Delivery Item edges ---
    for row in conn.execute("SELECT * FROM delivery_items"):
        dl_id = f"Delivery:{row['deliveryDocument']}"
        # Edge: Delivery -> SalesOrder (FULFILLS)
        if row["referenceSdDocument"] and row["referenceSdDocument"] != "":
            so_id = f"SalesOrder:{row['referenceSdDocument']}"
            if G.has_node(dl_id) and G.has_node(so_id):
                G.add_edge(dl_id, so_id,
                           relationship="FULFILLS",
                           item=row["deliveryDocumentItem"])
        # Edge: Delivery -> Product
        if row["material"] and row["material"] != "":
            prod_id = f"Product:{row['material']}"
            if G.has_node(dl_id) and G.has_node(prod_id):
                G.add_edge(dl_id, prod_id,
                           relationship="DELIVERS_PRODUCT",
                           quantity=row["actualDeliveryQuantity"])
        # Edge: Delivery -> Plant
        if row["plant"] and row["plant"] != "":
            plant_id = f"Plant:{row['plant']}"
            if G.has_node(dl_id) and G.has_node(plant_id):
                G.add_edge(dl_id, plant_id,
                           relationship="SHIPS_FROM",
                           item=row["deliveryDocumentItem"])

    # --- Add Billing nodes ---
    for row in conn.execute("SELECT * FROM billing_headers"):
        G.add_node(f"Billing:{row['billingDocument']}", **{
            "type": "Billing",
            "id": row["billingDocument"],
            "label": f"INV {row['billingDocument']}",
            "creationDate": row["creationDate"],
            "totalNetAmount": row["totalNetAmount"],
            "currency": row["transactionCurrency"],
            "accountingDocument": row["accountingDocument"],
            "status": row["overallSDProcessStatus"],
        })
        # Edge: Billing -> Customer
        if row["soldToParty"] and row["soldToParty"] != "0":
            cust_id = f"Customer:{row['soldToParty']}"
            if G.has_node(cust_id):
                G.add_edge(f"Billing:{row['billingDocument']}", cust_id,
                           relationship="BILLED_TO")

    # --- Add Billing Item edges ---
    for row in conn.execute("SELECT * FROM billing_items"):
        bill_id = f"Billing:{row['billingDocument']}"
        # Edge: Billing -> Delivery (INVOICES) 
        if row["referenceSdDocument"] and row["referenceSdDocument"] != "":
            dl_id = f"Delivery:{row['referenceSdDocument']}"
            if G.has_node(bill_id) and G.has_node(dl_id):
                G.add_edge(bill_id, dl_id,
                           relationship="INVOICES",
                           item=row["billingDocumentItem"])
        # Edge: Billing -> SalesOrder (via salesDocument)
        if row["salesDocument"] and row["salesDocument"] != "":
            so_id = f"SalesOrder:{row['salesDocument']}"
            if G.has_node(bill_id) and G.has_node(so_id):
                G.add_edge(bill_id, so_id,
                           relationship="BILLS_ORDER",
                           item=row["billingDocumentItem"])
        # Edge: Billing -> Product
        if row["material"] and row["material"] != "":
            prod_id = f"Product:{row['material']}"
            if G.has_node(bill_id) and G.has_node(prod_id):
                G.add_edge(bill_id, prod_id,
                           relationship="BILLS_PRODUCT")

    # --- Add Cancellation edges ---
    for row in conn.execute("SELECT * FROM billing_cancellations"):
        cancel_id = f"Billing:{row['billingDocument']}"
        if row["cancelledBillingDocument"]:
            orig_id = f"Billing:{row['cancelledBillingDocument']}"
            if G.has_node(orig_id):
                # Add the cancellation as a node too
                G.add_node(cancel_id, **{
                    "type": "Cancellation",
                    "id": row["billingDocument"],
                    "label": f"CANCEL {row['billingDocument']}",
                    "cancelledDocument": row["cancelledBillingDocument"],
                    "creationDate": row["creationDate"],
                })
                G.add_edge(cancel_id, orig_id, relationship="CANCELS")

    # --- Add Payment nodes ---
    for row in conn.execute("SELECT * FROM payments"):
        pay_id = f"Payment:{row['companyCode']}-{row['fiscalYear']}-{row['accountingDocument']}"
        G.add_node(pay_id, **{
            "type": "Payment",
            "id": f"{row['companyCode']}-{row['fiscalYear']}-{row['accountingDocument']}",
            "label": f"PAY {row['accountingDocument']}",
            "amount": row["amountInCompanyCodeCurrency"],
            "currency": row["companyCodeCurrency"],
            "documentDate": row["documentDate"],
            "postingDate": row["postingDate"],
            "isCleared": row["isCleared"],
        })
        # Edge: Payment -> Customer
        if row["customer"] and row["customer"] != "0":
            cust_id = f"Customer:{row['customer']}"
            if G.has_node(cust_id):
                G.add_edge(pay_id, cust_id, relationship="PAID_BY")

    # --- Add Journal Entry -> Billing edges ---
    for row in conn.execute("SELECT * FROM journal_entries"):
        if row["originalReferenceDocument"] and row["originalReferenceDocument"] != "":
            bill_id = f"Billing:{row['originalReferenceDocument']}"
            pay_id = f"Payment:{row['companyCode']}-{row['fiscalYear']}-{row['accountingDocument']}"
            if G.has_node(bill_id) and G.has_node(pay_id):
                G.add_edge(pay_id, bill_id, relationship="SETTLES")

    # --- Add Address edges ---
    for row in conn.execute("SELECT * FROM partner_addresses"):
        addr_id = f"Address:{row['businessPartner']}"
        cust_id = f"Customer:{row['businessPartner']}"
        if G.has_node(cust_id):
            G.add_node(addr_id, **{
                "type": "Address",
                "id": row["businessPartner"],
                "label": f"{row['cityName'] or ''}, {row['country'] or ''}",
                "city": row["cityName"],
                "region": row["region"],
                "country": row["country"],
                "postalCode": row["postalCode"],
            })
            G.add_edge(cust_id, addr_id, relationship="LOCATED_AT")

    conn.close()
    return G


def graph_to_cytoscape(G, nodes_subset=None):
    """Convert graph (or subset) to Cytoscape.js JSON format."""
    elements = []

    target_nodes = nodes_subset if nodes_subset else G.nodes()

    for node_id in target_nodes:
        if not G.has_node(node_id):
            continue
        data = dict(G.nodes[node_id])
        data["id"] = node_id
        elements.append({"data": data, "group": "nodes"})

    # Add edges between visible nodes
    for u, v, edge_data in G.edges(data=True):
        if u in target_nodes and v in target_nodes:
            elements.append({
                "data": {
                    "id": f"{u}->{v}",
                    "source": u,
                    "target": v,
                    **{k: str(val) for k, val in edge_data.items() if val is not None}
                },
                "group": "edges"
            })

    return elements


def get_overview_graph(G, max_customers=10):
    """Get an overview subgraph showing top customers and their connected entities (1-hop)."""
    # Find customers with most connections
    customer_nodes = [n for n, d in G.nodes(data=True) if d.get("type") == "Customer"]
    customer_degrees = [(n, G.degree(n)) for n in customer_nodes]
    customer_degrees.sort(key=lambda x: x[1], reverse=True)
    top_customers = [n for n, _ in customer_degrees[:max_customers]]

    # Collect 1-hop neighbors
    visible = set(top_customers)
    for cust in top_customers:
        for neighbor in G.predecessors(cust):
            visible.add(neighbor)
        for neighbor in G.successors(cust):
            visible.add(neighbor)

    return graph_to_cytoscape(G, visible)


def get_node_neighbors(G, node_id):
    """Get a node and all its direct neighbors in Cytoscape format."""
    if not G.has_node(node_id):
        return None

    visible = {node_id}
    for neighbor in G.predecessors(node_id):
        visible.add(neighbor)
    for neighbor in G.successors(node_id):
        visible.add(neighbor)

    return graph_to_cytoscape(G, visible)


def get_node_detail(G, node_id):
    """Get full details of a single node."""
    if not G.has_node(node_id):
        return None
    data = dict(G.nodes[node_id])
    data["id"] = node_id

    # Count connections
    in_edges = [(u, dict(d)) for u, _, d in G.in_edges(node_id, data=True)]
    out_edges = [(v, dict(d)) for _, v, d in G.out_edges(node_id, data=True)]

    return {
        "node": data,
        "incoming": [{"from": u, "fromLabel": G.nodes[u].get("label", u), "fromType": G.nodes[u].get("type", ""),  **e} for u, e in in_edges],
        "outgoing": [{"to": v, "toLabel": G.nodes[v].get("label", v), "toType": G.nodes[v].get("type", ""), **e} for v, e in out_edges],
    }


def get_graph_stats(G):
    """Get summary statistics of the graph."""
    type_counts = {}
    for _, data in G.nodes(data=True):
        t = data.get("type", "Unknown")
        type_counts[t] = type_counts.get(t, 0) + 1

    rel_counts = {}
    for _, _, data in G.edges(data=True):
        r = data.get("relationship", "Unknown")
        rel_counts[r] = rel_counts.get(r, 0) + 1

    return {
        "totalNodes": G.number_of_nodes(),
        "totalEdges": G.number_of_edges(),
        "nodeTypes": type_counts,
        "relationshipTypes": rel_counts,
    }


def search_nodes(G, query, limit=20):
    """Search nodes by label or ID (case-insensitive)."""
    query_lower = query.lower()
    results = []
    for node_id, data in G.nodes(data=True):
        label = data.get("label", "").lower()
        nid = data.get("id", "").lower() if isinstance(data.get("id"), str) else str(data.get("id", "")).lower()
        if query_lower in label or query_lower in nid or query_lower in node_id.lower():
            results.append({
                "id": node_id,
                "label": data.get("label", node_id),
                "type": data.get("type", "Unknown"),
            })
            if len(results) >= limit:
                break
    return results
