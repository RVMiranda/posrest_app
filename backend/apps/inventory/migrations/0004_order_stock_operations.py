from django.conf import settings
from django.db import migrations

WRITER = "posrest_inventory_writer"
REVIEW_TABLE = "inventory_inventorywastereview"
ROUTINES = (
    "public.inventory_post_sale(bigint,bigint,bigint,bigint,bigint,integer,uuid,text,timestamptz)",
    "public.inventory_open_waste_review(bigint,bigint,text,timestamptz)",
    "public.inventory_resolve_waste_review(bigint,bigint,text,text,uuid,text,timestamptz)",
)

SQL = """
CREATE FUNCTION public.inventory_post_sale(
    p_item bigint, p_product bigint, p_order bigint, p_line bigint, p_actor bigint,
    p_quantity integer, p_key uuid, p_intent text, p_instant timestamptz
) RETURNS TABLE(movement_id bigint, created boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    item public.inventory_inventoryitem%ROWTYPE;
    balance public.inventory_inventorybalance%ROWTYPE;
    prior public.inventory_inventorymovement%ROWTYPE;
BEGIN
    IF p_quantity IS NULL OR p_quantity <= 0 OR p_order IS NULL OR p_order <= 0
       OR p_line IS NULL OR p_line <= 0 OR p_product IS NULL OR p_product <= 0
       OR p_key IS NULL OR p_intent IS NULL OR p_intent !~ '^[0-9a-f]{64}$'
       OR p_instant IS NULL OR NOT isfinite(p_instant) THEN
        RAISE EXCEPTION USING ERRCODE = 'PI002', MESSAGE = 'Los datos de la venta no son válidos.';
    END IF;
    SELECT * INTO STRICT item FROM public.inventory_inventoryitem WHERE id = p_item FOR NO KEY UPDATE;
    SELECT * INTO prior FROM public.inventory_inventorymovement
    WHERE movement_type = 'sale' AND reference_order_item_id = p_line;
    IF FOUND THEN
        IF (prior.item_id, prior.reference_order_id, prior.actor_id, prior.quantity_delta,
            prior.idempotency_key, prior.intent_fingerprint)
           IS DISTINCT FROM (p_item, p_order, p_actor, -p_quantity::numeric, p_key, p_intent) THEN
            RAISE EXCEPTION USING ERRCODE = 'PI001', MESSAGE = 'La entrada ya tiene otro descuento registrado.';
        END IF;
        RETURN QUERY SELECT prior.id, false;
        RETURN;
    END IF;
    IF NOT item.is_active OR item.menu_product_id IS DISTINCT FROM p_product
       OR item.item_type <> 'countable' OR item.unit <> 'piece' THEN
        RAISE EXCEPTION USING ERRCODE = 'PI001', MESSAGE = 'El vínculo de almacén dejó de estar disponible.';
    END IF;
    SELECT * INTO STRICT balance FROM public.inventory_inventorybalance WHERE item_id = p_item FOR UPDATE;
    IF balance.stock_quantity < p_quantity THEN
        RAISE EXCEPTION USING ERRCODE = 'PI001', MESSAGE = 'La existencia cambió. Revisa las cantidades de la comanda.';
    END IF;
    INSERT INTO public.inventory_inventorymovement
        (item_id, movement_type, quantity_delta, stock_before, stock_after, unit, unit_cost_snapshot,
         actor_id, occurred_at, reason_code, notes, idempotency_key, intent_fingerprint,
         reference_order_id, reference_order_item_id)
    VALUES (p_item, 'sale', -p_quantity, balance.stock_quantity, balance.stock_quantity - p_quantity,
            item.unit, item.unit_cost, p_actor, p_instant, '', '', p_key, p_intent, p_order, p_line)
    RETURNING id INTO movement_id;
    UPDATE public.inventory_inventorybalance
    SET stock_quantity = stock_quantity - p_quantity, revision = revision + 1 WHERE item_id = p_item;
    created := true;
    RETURN NEXT;
END;
$$;

CREATE FUNCTION public.inventory_open_waste_review(p_sale bigint, p_actor bigint, p_reason text, p_instant timestamptz)
RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE review_id bigint;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.inventory_inventorymovement WHERE id = p_sale AND movement_type = 'sale')
       OR p_instant IS NULL OR NOT isfinite(p_instant) THEN
        RAISE EXCEPTION USING ERRCODE = 'PI002', MESSAGE = 'La revisión requiere una venta de origen válida.';
    END IF;
    INSERT INTO public.inventory_inventorywastereview
        (source_sale_id, status, reason_code, created_by_id, created_at, resolution_note)
    VALUES (p_sale, 'pending_review', p_reason, p_actor, p_instant, '')
    ON CONFLICT (source_sale_id) DO NOTHING RETURNING id INTO review_id;
    RETURN review_id;
END;
$$;

CREATE FUNCTION public.inventory_resolve_waste_review(
    p_review bigint, p_actor bigint, p_status text, p_note text, p_key uuid, p_intent text, p_instant timestamptz
) RETURNS TABLE(movement_id bigint, changed boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    review public.inventory_inventorywastereview%ROWTYPE;
    sale public.inventory_inventorymovement%ROWTYPE;
    balance public.inventory_inventorybalance%ROWTYPE;
    total numeric;
BEGIN
    IF p_status IS NULL OR p_status NOT IN ('confirmed_waste', 'restocked')
       OR p_note IS NULL OR length(p_note) > 255 OR p_instant IS NULL OR NOT isfinite(p_instant)
       OR (p_status = 'restocked' AND (p_key IS NULL OR p_intent IS NULL OR p_intent !~ '^[0-9a-f]{64}$')) THEN
        RAISE EXCEPTION USING ERRCODE = 'PI002', MESSAGE = 'La resolución de merma no es válida.';
    END IF;
    SELECT * INTO STRICT review FROM public.inventory_inventorywastereview WHERE id = p_review FOR NO KEY UPDATE;
    IF review.status <> 'pending_review' THEN
        IF review.status <> p_status THEN
            RAISE EXCEPTION USING ERRCODE = 'PI001', MESSAGE = 'La revisión ya tiene una decisión distinta.';
        END IF;
        RETURN QUERY SELECT (SELECT id FROM public.inventory_inventorymovement
                             WHERE source_sale_id = review.source_sale_id AND movement_type = 'sale_reversal'), false;
        RETURN;
    END IF;
    SELECT * INTO STRICT sale FROM public.inventory_inventorymovement
    WHERE id = review.source_sale_id AND movement_type = 'sale';
    IF p_status = 'restocked' THEN
        PERFORM id FROM public.inventory_inventoryitem WHERE id = sale.item_id FOR NO KEY UPDATE;
        SELECT * INTO STRICT balance FROM public.inventory_inventorybalance WHERE item_id = sale.item_id FOR UPDATE;
        total := balance.stock_quantity - sale.quantity_delta;
        IF total > 999999999.999 THEN
            RAISE EXCEPTION USING ERRCODE = 'PI001', MESSAGE = 'El reingreso superaría la existencia máxima.';
        END IF;
        INSERT INTO public.inventory_inventorymovement
            (item_id, movement_type, quantity_delta, stock_before, stock_after, unit, unit_cost_snapshot,
             actor_id, occurred_at, reason_code, notes, idempotency_key, intent_fingerprint, source_sale_id)
        VALUES (sale.item_id, 'sale_reversal', -sale.quantity_delta, balance.stock_quantity, total,
                sale.unit, sale.unit_cost_snapshot, p_actor, p_instant, '', '', p_key, p_intent, sale.id)
        RETURNING id INTO movement_id;
        UPDATE public.inventory_inventorybalance SET stock_quantity = total, revision = revision + 1
        WHERE item_id = sale.item_id;
    END IF;
    UPDATE public.inventory_inventorywastereview SET status = p_status, resolution_note = p_note,
        resolved_by_id = p_actor, resolved_at = p_instant WHERE id = p_review;
    changed := true;
    RETURN NEXT;
END;
$$;

CREATE FUNCTION public.inventory_check_review_pair()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    sale_id bigint;
    sale public.inventory_inventorymovement%ROWTYPE;
    reversal public.inventory_inventorymovement%ROWTYPE;
    decision text;
BEGIN
    IF TG_TABLE_NAME = 'inventory_inventorymovement' THEN
        sale_id := NEW.source_sale_id;
    ELSIF TG_OP = 'DELETE' THEN
        sale_id := OLD.source_sale_id;
    ELSE
        sale_id := NEW.source_sale_id;
        IF TG_OP = 'UPDATE' AND OLD.source_sale_id IS DISTINCT FROM NEW.source_sale_id THEN
            RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'La venta de origen de una revisión es inmutable.';
        END IF;
    END IF;
    SELECT status INTO decision FROM public.inventory_inventorywastereview WHERE source_sale_id = sale_id;
    SELECT * INTO reversal FROM public.inventory_inventorymovement
    WHERE source_sale_id = sale_id AND movement_type = 'sale_reversal';
    IF coalesce(decision = 'restocked', false) <> (reversal.id IS NOT NULL) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'La revisión y su reversión deben confirmarse juntas.';
    END IF;
    IF decision IS NOT NULL THEN
        SELECT * INTO sale FROM public.inventory_inventorymovement WHERE id = sale_id AND movement_type = 'sale';
        IF sale.id IS NULL OR (reversal.id IS NOT NULL AND
            (reversal.item_id, reversal.quantity_delta, reversal.unit, reversal.unit_cost_snapshot)
            IS DISTINCT FROM (sale.item_id, -sale.quantity_delta, sale.unit, sale.unit_cost_snapshot)) THEN
            RAISE EXCEPTION USING ERRCODE = '23514', MESSAGE = 'La revisión o reversión no coincide con la venta.';
        END IF;
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER inventory_check_review
AFTER INSERT OR UPDATE OR DELETE ON public.inventory_inventorywastereview
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.inventory_check_review_pair();
CREATE CONSTRAINT TRIGGER inventory_check_reversal
AFTER INSERT ON public.inventory_inventorymovement
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.movement_type = 'sale_reversal')
EXECUTE FUNCTION public.inventory_check_review_pair();

CREATE FUNCTION public.inventory_guard_menu_link()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF OLD.menu_product_id IS NOT NULL AND OLD.menu_product_id IS DISTINCT FROM NEW.menu_product_id
       AND EXISTS (SELECT 1 FROM public.inventory_inventorymovement WHERE item_id = OLD.id AND movement_type = 'sale') THEN
        RAISE EXCEPTION USING ERRCODE = 'PI001', MESSAGE = 'El vínculo tiene ventas históricas y se debe conservar.';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER inventory_guard_menu_link BEFORE UPDATE OF menu_product_id ON public.inventory_inventoryitem
FOR EACH ROW EXECUTE FUNCTION public.inventory_guard_menu_link();
"""

REVERSE_SQL = """
DROP TRIGGER inventory_guard_menu_link ON public.inventory_inventoryitem;
DROP TRIGGER inventory_check_reversal ON public.inventory_inventorymovement;
DROP TRIGGER inventory_check_review ON public.inventory_inventorywastereview;
DROP FUNCTION public.inventory_guard_menu_link();
DROP FUNCTION public.inventory_check_review_pair();
""" + "\n".join(f"DROP FUNCTION {routine};" for routine in ROUTINES)


def protect_reviews(apps, schema_editor):
    runtime = getattr(settings, "AUDIT_RUNTIME_DB_ROLE", None)
    quote = schema_editor.quote_name
    with schema_editor.connection.cursor() as cursor:
        for routine in ROUTINES:
            cursor.execute(f"REVOKE ALL ON FUNCTION {routine} FROM PUBLIC")
        if not runtime:
            if getattr(settings, "AUDIT_REQUIRE_RUNTIME_DB_ROLE", False):
                raise RuntimeError("Define el rol cotidiano y ejecuta init-roles.sh antes de migrar Inventario.")
            return
        cursor.execute(
            """SELECT NOT r.rolsuper AND NOT w.rolcanlogin AND NOT w.rolsuper AND NOT w.rolcreaterole
                      AND NOT w.rolcreatedb AND pg_has_role(current_user, w.oid, 'MEMBER')
                      AND NOT pg_has_role(r.oid, w.oid, 'MEMBER')
                      AND NOT pg_has_role(r.rolname, current_user, 'MEMBER')
               FROM pg_roles r CROSS JOIN pg_roles w WHERE r.rolname=%s AND w.rolname=%s""",
            [runtime, WRITER],
        )
        if cursor.fetchone() != (True,):
            raise RuntimeError("Verifica la separación de roles de Inventario antes de migrar.")
        cursor.execute(f"REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.{REVIEW_TABLE} FROM {quote(runtime)}")
        cursor.execute(f"GRANT SELECT ON public.{REVIEW_TABLE} TO {quote(runtime)}")
        for table in (REVIEW_TABLE, "inventory_inventorybalance", "inventory_inventorymovement"):
            cursor.execute(
                """SELECT has_table_privilege(%s, %s, 'INSERT,UPDATE,DELETE,TRUNCATE')
                       OR has_any_column_privilege(%s, %s, 'INSERT,UPDATE')""",
                [runtime, f"public.{table}", runtime, f"public.{table}"],
            )
            if cursor.fetchone()[0]:
                raise RuntimeError("El rol cotidiano conserva escritura directa sobre Inventario.")
        cursor.execute(f"""GRANT SELECT, INSERT, UPDATE (status, resolution_note, resolved_by_id, resolved_at)
                       ON public.{REVIEW_TABLE} TO {quote(WRITER)}""")
        cursor.execute(f"GRANT USAGE ON SEQUENCE public.{REVIEW_TABLE}_id_seq TO {quote(WRITER)}")
        for routine in ROUTINES:
            cursor.execute(f"ALTER FUNCTION {routine} OWNER TO {quote(WRITER)}")
            cursor.execute(f"GRANT EXECUTE ON FUNCTION {routine} TO {quote(runtime)}")


class Migration(migrations.Migration):
    dependencies = [("inventory", "0003_inventorywastereview")]
    operations = [
        migrations.RunSQL(SQL, REVERSE_SQL),
        migrations.RunPython(protect_reviews, migrations.RunPython.noop),
    ]
