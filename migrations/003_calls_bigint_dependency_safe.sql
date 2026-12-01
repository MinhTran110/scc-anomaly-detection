-- Safely standardize calls.call_id to BIGINT when dependent materialized views
-- exist. Review and run manually; this migration is never run by the producer.
-- No table or call row is deleted. Materialized-view contents are rebuilt.
BEGIN;

CREATE TEMP TABLE _calls_call_id_matviews (
    schema_name text NOT NULL,
    view_name text NOT NULL,
    view_definition text NOT NULL,
    index_definitions text[] NOT NULL DEFAULT '{}'
) ON COMMIT DROP;

-- Capture every materialized view that directly depends on calls.call_id,
-- including its indexes, before PostgreSQL changes the source column type.
INSERT INTO _calls_call_id_matviews (schema_name, view_name, view_definition, index_definitions)
SELECT ns.nspname,
       mv.relname,
       pg_get_viewdef(mv.oid, true),
       COALESCE(
           array_agg(ix.indexdef ORDER BY ix.indexname)
               FILTER (WHERE ix.indexname IS NOT NULL),
           '{}'
       )
FROM pg_depend dep
JOIN pg_rewrite rw ON rw.oid = dep.objid
JOIN pg_class mv ON mv.oid = rw.ev_class
JOIN pg_namespace ns ON ns.oid = mv.relnamespace
LEFT JOIN pg_indexes ix
       ON ix.schemaname = ns.nspname
      AND ix.tablename = mv.relname
WHERE dep.refobjid = 'public.calls'::regclass
  AND dep.refobjsubid = (
      SELECT attnum
      FROM pg_attribute
      WHERE attrelid = 'public.calls'::regclass
        AND attname = 'call_id'
  )
  AND mv.relkind = 'm'
GROUP BY ns.nspname, mv.relname, mv.oid;

DO $$
DECLARE
    item record;
    index_sql text;
BEGIN
    FOR item IN SELECT * FROM _calls_call_id_matviews LOOP
        EXECUTE format('DROP MATERIALIZED VIEW %I.%I', item.schema_name, item.view_name);
    END LOOP;

    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'calls'
          AND column_name = 'call_id'
          AND data_type = 'integer'
    ) THEN
        IF EXISTS (
            SELECT 1 FROM public.calls
            WHERE call_id < 0 OR call_id > 9223372036854775807
        ) THEN
            RAISE EXCEPTION 'calls.call_id contains values outside BIGINT range';
        END IF;

        ALTER TABLE public.calls ALTER COLUMN call_id TYPE BIGINT;
    END IF;

    FOR item IN SELECT * FROM _calls_call_id_matviews LOOP
        EXECUTE format(
            'CREATE MATERIALIZED VIEW %I.%I AS %s WITH NO DATA',
            item.schema_name,
            item.view_name,
            item.view_definition
        );

        FOREACH index_sql IN ARRAY item.index_definitions LOOP
            EXECUTE index_sql;
        END LOOP;

        EXECUTE format(
            'REFRESH MATERIALIZED VIEW %I.%I',
            item.schema_name,
            item.view_name
        );
    END LOOP;
END $$;

-- Keep identity generation safe after explicit historical IDs.
DO $$
DECLARE
    seq_name text;
    max_id bigint;
BEGIN
    SELECT pg_get_serial_sequence('public.calls', 'call_id') INTO seq_name;
    SELECT COALESCE(MAX(call_id), 0) INTO max_id FROM public.calls;
    IF seq_name IS NOT NULL THEN
        PERFORM setval(seq_name::regclass, GREATEST(max_id, 1), max_id > 0);
    END IF;
END $$;

COMMIT;
