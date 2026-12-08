import asyncio
import os
import strawberry
from fastapi import Depends, HTTPException, Request
from graphql import GraphQLError, parse
from graphql.language import ast
from pydantic import BaseModel, Field
from strawberry.extensions import QueryDepthLimiter, MaxAliasesLimiter, MaxTokensLimiter, DisableIntrospection
from common import make_app, service_guard, required_secret, call, checked, audit

app = make_app("GraphQL")
guard = service_guard("GRAPHQL_SECRET")
ORDERS_SECRET = required_secret("ORDERS_SECRET")
INVENTORY_SECRET = required_secret("INVENTORY_SECRET")
CLIENTS_SECRET = required_secret("CLIENTS_SECRET")
ORDERS_URL = os.getenv("ORDERS_URL", "http://127.0.0.1:9003")
INVENTORY_URL = os.getenv("INVENTORY_URL", "http://127.0.0.1:9001")
CLIENTS_URL = os.getenv("CLIENTS_URL", "http://127.0.0.1:9002")


@strawberry.type
class OrderItemEnrichedType:
    product_id: int
    product_name: str
    quantity: int
    unit_price: int
    category: str
    image: str


@strawberry.type
class OrderSummaryType:
    id: int
    status: str
    total: int
    shipping_address: str
    cancel_reason: str | None
    client_email: str
    items: list[OrderItemEnrichedType]


@strawberry.type
class ClientDashboardType:
    full_name: str
    email: str
    run: str
    address: str
    orders: list[OrderSummaryType]
    total_orders: int
    next_offset: int | None
    warnings: list[str]


@strawberry.type
class Query:
    @strawberry.field
    async def mi_panel_pedidos(self, info: strawberry.Info, limit: int = 10, offset: int = 0) -> ClientDashboardType:
        if not 1 <= limit <= 20 or offset < 0:
            raise GraphQLError("Paginación inválida: limit entre 1 y 20; offset no negativo")
        request = info.context["request"]
        client_id = request.headers.get("x-authenticated-client-id")
        if not client_id:
            raise GraphQLError("Identidad requerida")
        # Mi panel siempre corresponde a su propietario, también para un administrador.
        audit("orders_requested", target="orders", method="GET", route="/orders")
        profile_response, order_response = await asyncio.gather(
            call("GET", f"{CLIENTS_URL}/me", headers={"X-Service-Secret": CLIENTS_SECRET, "X-Authenticated-Client-Id": client_id}),
            call("GET", f"{ORDERS_URL}/orders", params={"limit": limit, "offset": offset}, headers={
                "X-Service-Secret": ORDERS_SECRET, "X-Authenticated-Client-Id": client_id, "X-User-Role": "cliente"}))
        profile, page = checked(profile_response), checked(order_response)
        ids = sorted({i["product_id"] for o in page["orders"] for i in o["items"]})
        products = {}
        warnings = []
        # Una llamada por lote de IDs, nunca una llamada por ítem.
        try:
            responses = await asyncio.gather(*[
                call("GET", f"{INVENTORY_URL}/products", timeout=3.0, params={"ids": ",".join(map(str, ids[n:n+100])), "limit": 100},
                     headers={"X-Service-Secret": INVENTORY_SECRET}) for n in range(0, len(ids), 100)])
            for response in responses:
                products.update({p["id"]: p for p in checked(response)["products"]})
        except HTTPException:
            warnings.append("Inventario no disponible: se muestra el detalle histórico del pedido")
        orders = []
        for o in page["orders"]:
            items = [OrderItemEnrichedType(**i, category=products.get(i["product_id"], {}).get("category", "Sin información"),
                     image=products.get(i["product_id"], {}).get("image", "imagenes/Vintage graphic tee.jpg")) for i in o["items"]]
            orders.append(OrderSummaryType(**{k: o[k] for k in ("id", "status", "total", "shipping_address", "cancel_reason", "client_email")}, items=items))
        return ClientDashboardType(full_name=profile["full_name"], email=profile["email"], run=profile["run"],
            address=profile["address"], orders=orders, total_orders=page["total"],
            next_offset=offset+limit if offset+limit < page["total"] else None, warnings=warnings)


schema = strawberry.Schema(query=Query, extensions=[lambda: QueryDepthLimiter(max_depth=4),
    lambda: MaxAliasesLimiter(max_alias_count=3), lambda: MaxTokensLimiter(max_token_count=500), DisableIntrospection])


class GraphQLRequest(BaseModel):
    query: str = Field(min_length=1, max_length=12000)
    variables: dict | None = None
    operationName: str | None = Field(default=None, max_length=100)


def query_budget(query):
    """Cota conservadora: 20 pedidos x 50 ítems; expande fragmentos con límites."""
    doc = parse(query, max_tokens=500)
    fragments = {d.name.value: d for d in doc.definitions if isinstance(d, ast.FragmentDefinitionNode)}
    operations = [d for d in doc.definitions if isinstance(d, ast.OperationDefinitionNode)]
    if len(operations) != 1:
        raise GraphQLError("Se permite una operación por solicitud")
    roots = 0
    cost = 0

    def visit(selection_set, factor=1, depth=0, seen=frozenset()):
        nonlocal roots, cost
        if depth > 8:
            raise GraphQLError("Profundidad o fragmentos excesivos")
        for node in selection_set.selections:
            if isinstance(node, ast.FragmentSpreadNode):
                if node.name.value in seen or node.name.value not in fragments:
                    raise GraphQLError("Fragmento inválido")
                visit(fragments[node.name.value].selection_set, factor, depth, seen | {node.name.value})
            elif isinstance(node, ast.InlineFragmentNode):
                visit(node.selection_set, factor, depth, seen)
            else:
                if depth == 0:
                    roots += 1
                cost += factor
                if cost > 12000 or roots > 1:
                    raise GraphQLError("Costo de consulta excedido")
                if node.selection_set:
                    multiplier = 20 if node.name.value == "orders" else 50 if node.name.value == "items" else 1
                    visit(node.selection_set, factor * multiplier, depth + 1, seen)
    visit(operations[0].selection_set)


@app.post("/graphql", dependencies=[Depends(guard)])
async def graphql_endpoint(body: GraphQLRequest, request: Request):
    try:
        query_budget(body.query)
    except GraphQLError as exc:
        return {"data": None, "errors": [{"message": exc.message}]}
    try:
        async with asyncio.timeout(7):
            result = await schema.execute(body.query, variable_values=body.variables,
                operation_name=body.operationName, context_value={"request": request})
    except TimeoutError:
        return {"data": None, "errors": [{"message": "Tiempo máximo de consulta excedido"}]}
    response = {"data": result.data}
    if result.errors:
        response["errors"] = [{"message": e.message if e.original_error is None or isinstance(e.original_error, GraphQLError)
                              else "No fue posible completar la consulta"} for e in result.errors]
    return response
