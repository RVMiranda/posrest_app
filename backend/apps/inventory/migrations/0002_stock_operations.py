from django.conf import settings
from django.db import migrations

WRITER = "posrest_inventory_writer"
POST_SIGNATURE = (
    "public.inventory_post_movement(bigint,bigint,text,numeric,uuid,text,bigint,boolean,text,text,numeric,timestamptz)"
)

SQL = """
CREATE FUNCTION public.inventory_initialize_balance()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    INSERT INTO public.inventory_inventorybalance (item_id, stock_quantity, revision)
    VALUES (NEW.id, 0, 0);
    RETURN NEW;
END;
$$;

CREATE FUNCTION public.inventory_guard_item()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF (NEW.unit, NEW.item_type) IS DISTINCT FROM (OLD.unit, OLD.item_type)
       AND EXISTS (SELECT 1 FROM public.inventory_inventorybalance b
                   WHERE b.item_id = OLD.id AND b.revision > 0) THEN
        RAISE EXCEPTION USING ERRCODE = 'PI004', MESSAGE = 'El artículo tiene historial de movimientos.';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION public.inventory_reject_movement_mutation()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    RAISE EXCEPTION USING ERRCODE = '55000', MESSAGE = 'El kardex admite solo inserciones.';
END;
$$;

CREATE FUNCTION public.inventory_post_movement(
    p_item bigint, p_actor bigint, p_kind text, p_amount numeric, p_key uuid, p_intent text,
    p_revision bigint, p_pin_verified boolean, p_reason text, p_notes text,
    p_cost numeric, p_occurred_at timestamptz
) RETURNS TABLE(movement_id bigint, created boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    item public.inventory_inventoryitem%ROWTYPE;
    balance public.inventory_inventorybalance%ROWTYPE;
    prior public.inventory_inventorymovement%ROWTYPE;
    delta numeric;
    total numeric;
BEGIN
    IF p_kind IS NULL OR p_kind NOT IN ('entry', 'waste', 'adjustment')
       OR p_key IS NULL OR p_intent IS NULL OR p_intent !~ '^[0-9a-f]{64}$'
       OR p_amount IS NULL OR p_amount NOT BETWEEN 0 AND 999999999.999 OR scale(p_amount) > 3
       OR p_occurred_at IS NULL OR NOT isfinite(p_occurred_at)
       OR p_notes IS NULL OR length(p_notes) > 255
       OR (p_cost IS NOT NULL AND (p_kind <> 'entry' OR p_cost NOT BETWEEN 0 AND 99999999.99 OR scale(p_cost) > 2))
       OR (p_kind = 'entry' AND p_reason IS DISTINCT FROM '')
       OR (p_kind <> 'entry' AND (p_reason IS NULL OR p_reason NOT IN
           ('expired','damaged','spill','preparation_loss','physical_count','other'))) THEN
        RAISE EXCEPTION USING ERRCODE = 'PI002', MESSAGE = 'Los datos del movimiento no son válidos.';
    END IF;

    SELECT * INTO item FROM public.inventory_inventoryitem i WHERE i.id = p_item FOR NO KEY UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE = 'PI003', MESSAGE = 'El artículo no existe.';
    END IF;
    SELECT * INTO prior FROM public.inventory_inventorymovement m
    WHERE m.item_id = p_item AND m.idempotency_key = p_key;
    IF FOUND THEN
        IF (prior.actor_id, prior.movement_type, prior.intent_fingerprint)
           IS DISTINCT FROM (p_actor, p_kind, p_intent) THEN
            RAISE EXCEPTION USING ERRCODE = 'PI001', MESSAGE = 'La clave corresponde a otra operación.';
        END IF;
        IF prior.quantity_delta < 0 AND p_pin_verified IS DISTINCT FROM true THEN
            RAISE EXCEPTION USING ERRCODE = 'PI001', MESSAGE = 'Vuelve a confirmar el ajuste o la merma con tu PIN.';
        END IF;
        RETURN QUERY SELECT prior.id, false;
        RETURN;
    END IF;

    IF NOT item.is_active THEN
        RAISE EXCEPTION USING ERRCODE = 'PI001', MESSAGE = 'El artículo está inactivo.';
    END IF;
    SELECT * INTO STRICT balance FROM public.inventory_inventorybalance b WHERE b.item_id = p_item FOR UPDATE;
    IF p_kind = 'adjustment' AND p_revision IS DISTINCT FROM balance.revision THEN
        RAISE EXCEPTION USING ERRCODE = 'PI001', MESSAGE = 'La existencia cambió. Revisa el saldo antes de ajustar.';
    END IF;
    IF item.unit = 'piece' AND p_amount <> trunc(p_amount) THEN
        RAISE EXCEPTION USING ERRCODE = 'PI002', MESSAGE = 'Las piezas requieren cantidades enteras.';
    END IF;
    delta := CASE p_kind
        WHEN 'entry' THEN p_amount WHEN 'waste' THEN -p_amount ELSE p_amount - balance.stock_quantity
    END;
    IF delta = 0 THEN
        RAISE EXCEPTION USING ERRCODE = 'PI002', MESSAGE = 'El movimiento debe cambiar la existencia.';
    END IF;
    IF delta < 0 AND p_pin_verified IS DISTINCT FROM true THEN
        RAISE EXCEPTION USING ERRCODE = 'PI001', MESSAGE = 'Vuelve a confirmar el ajuste o la merma con tu PIN.';
    END IF;
    total := balance.stock_quantity + delta;
    IF total NOT BETWEEN 0 AND 999999999.999 THEN
        RAISE EXCEPTION USING ERRCODE = 'PI001', MESSAGE = 'La existencia resultante queda fuera del intervalo permitido.';
    END IF;

    IF p_cost IS NOT NULL AND p_cost <> item.unit_cost THEN
        UPDATE public.inventory_inventoryitem
        SET unit_cost = p_cost, updated_at = p_occurred_at WHERE id = p_item;
    END IF;
    INSERT INTO public.inventory_inventorymovement
        (item_id, movement_type, quantity_delta, stock_before, stock_after, unit,
         unit_cost_snapshot, actor_id, occurred_at, reason_code, notes, idempotency_key, intent_fingerprint)
    VALUES
        (p_item, p_kind, delta, balance.stock_quantity, total, item.unit,
         coalesce(p_cost, item.unit_cost), p_actor, p_occurred_at, p_reason, p_notes, p_key, p_intent)
    RETURNING id INTO movement_id;
    UPDATE public.inventory_inventorybalance
    SET stock_quantity = total, revision = revision + 1 WHERE item_id = p_item;
    created := true;
    RETURN NEXT;
END;
$$;

CREATE TRIGGER inventory_balance_on_insert AFTER INSERT ON public.inventory_inventoryitem
FOR EACH ROW EXECUTE FUNCTION public.inventory_initialize_balance();
CREATE TRIGGER inventory_guard_item BEFORE UPDATE OF unit, item_type ON public.inventory_inventoryitem
FOR EACH ROW EXECUTE FUNCTION public.inventory_guard_item();
CREATE TRIGGER inventory_kardex_append_only BEFORE UPDATE OR DELETE ON public.inventory_inventorymovement
FOR EACH STATEMENT EXECUTE FUNCTION public.inventory_reject_movement_mutation();
"""

REVERSE_SQL = f"""
DROP TRIGGER inventory_kardex_append_only ON public.inventory_inventorymovement;
DROP TRIGGER inventory_guard_item ON public.inventory_inventoryitem;
DROP TRIGGER inventory_balance_on_insert ON public.inventory_inventoryitem;
DROP FUNCTION {POST_SIGNATURE};
DROP FUNCTION public.inventory_reject_movement_mutation();
DROP FUNCTION public.inventory_guard_item();
DROP FUNCTION public.inventory_initialize_balance();
"""


def protect_stock(apps, schema_editor):
    runtime = getattr(settings, "AUDIT_RUNTIME_DB_ROLE", None)
    quote = schema_editor.quote_name
    routines = ("public.inventory_initialize_balance()", POST_SIGNATURE)
    with schema_editor.connection.cursor() as cursor:
        for routine in routines:
            cursor.execute(f"REVOKE ALL ON FUNCTION {routine} FROM PUBLIC")
        if not runtime:
            if getattr(settings, "AUDIT_REQUIRE_RUNTIME_DB_ROLE", False):
                raise RuntimeError("Define el rol cotidiano y ejecuta init-roles.sh antes de migrar Inventario.")
            return
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM pg_roles r JOIN pg_roles w ON w.rolname = %s
                WHERE r.rolname = %s AND NOT r.rolsuper AND NOT w.rolcanlogin
                  AND NOT w.rolsuper AND NOT w.rolcreaterole AND NOT w.rolcreatedb
                  AND pg_has_role(current_user, w.oid, 'MEMBER')
                  AND NOT pg_has_role(r.oid, w.oid, 'MEMBER')
                  AND NOT pg_has_role(r.rolname, current_user, 'MEMBER')
            )
            """,
            [WRITER, runtime],
        )
        if not cursor.fetchone()[0]:
            raise RuntimeError("Verifica los roles separados y ejecuta init-roles.sh antes de migrar Inventario.")
        for table in ("inventory_inventorybalance", "inventory_inventorymovement"):
            cursor.execute(f"REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.{table} FROM {quote(runtime)}")
            cursor.execute(f"GRANT SELECT ON public.{table} TO {quote(runtime)}")
            cursor.execute(
                """SELECT has_table_privilege(%s, %s, 'INSERT, UPDATE, DELETE, TRUNCATE')
                       OR has_any_column_privilege(%s, %s, 'INSERT, UPDATE')""",
                [runtime, f"public.{table}", runtime, f"public.{table}"],
            )
            if cursor.fetchone()[0]:
                raise RuntimeError("El rol cotidiano conserva escritura directa sobre Inventario.")
        cursor.execute(f"GRANT SELECT, INSERT, UPDATE ON public.inventory_inventorybalance TO {quote(WRITER)}")
        cursor.execute(f"GRANT SELECT, INSERT ON public.inventory_inventorymovement TO {quote(WRITER)}")
        cursor.execute(f"GRANT SELECT, UPDATE (unit_cost, updated_at) ON public.inventory_inventoryitem TO {quote(WRITER)}")
        cursor.execute(f"GRANT USAGE ON SEQUENCE public.inventory_inventorymovement_id_seq TO {quote(WRITER)}")
        for routine in routines:
            cursor.execute(f"ALTER FUNCTION {routine} OWNER TO {quote(WRITER)}")
        cursor.execute(f"GRANT EXECUTE ON FUNCTION {POST_SIGNATURE} TO {quote(runtime)}")


class Migration(migrations.Migration):
    dependencies = [("inventory", "0001_initial")]

    operations = [
        migrations.RunSQL(SQL, REVERSE_SQL),
        migrations.RunPython(protect_stock, migrations.RunPython.noop),
    ]
