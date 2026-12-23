SELECT id, title, company, url 
FROM public.jobs
WHERE title ILIKE '%Python%'
LIMIT 5;