-- Run as postgres in djinni_jobs. Keeps existing vacancies.
BEGIN;
CREATE TABLE IF NOT EXISTS public.jobs (
    id TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'djinni',
    title TEXT, company TEXT, description TEXT, url TEXT,
    english_level TEXT, location TEXT, salary TEXT,
    experience_years INTEGER, remote BOOLEAN, details TEXT[],
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (source, id)
);
ALTER TABLE public.jobs
    ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'djinni',
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP;
ALTER TABLE public.jobs ALTER COLUMN title TYPE TEXT;
ALTER TABLE public.jobs ALTER COLUMN company TYPE TEXT;
DO $$
DECLARE
    key_name TEXT;
    key_columns TEXT[];
BEGIN
    SELECT conname, ARRAY(
        SELECT attname::TEXT
        FROM unnest(conkey) WITH ORDINALITY AS keys(attnum, position)
        JOIN pg_attribute USING (attnum)
        WHERE attrelid = 'public.jobs'::regclass ORDER BY position
    ) INTO key_name, key_columns
    FROM pg_constraint WHERE conrelid = 'public.jobs'::regclass AND contype = 'p';
    IF key_columns = ARRAY['id']::TEXT[] THEN
        EXECUTE format('ALTER TABLE public.jobs DROP CONSTRAINT %I', key_name);
        ALTER TABLE public.jobs ADD PRIMARY KEY (source, id);
    ELSIF key_name IS NULL THEN
        ALTER TABLE public.jobs ADD PRIMARY KEY (source, id);
    ELSIF key_columns <> ARRAY['source', 'id']::TEXT[] THEN
        RAISE EXCEPTION 'Unexpected primary key on public.jobs';
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS jobs_source_updated_idx
    ON public.jobs (source, updated_at DESC, id);
GRANT USAGE ON SCHEMA public TO djinni_app;
GRANT SELECT, INSERT, UPDATE ON public.jobs TO djinni_app;
COMMIT;
