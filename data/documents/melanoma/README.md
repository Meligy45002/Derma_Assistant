# Melanoma (الورم الأسود الخبيث (ميلانوما))

Corpus scaffolding. Add **licensed** guideline documents (PDF, cleaned text) for
Melanoma. Suggested sources (check licence before indexing; nothing is
downloaded automatically): American Academy of Dermatology melanoma guidelines, British Association of Dermatologists, NICE, WHO.

Requirements per source (Derma Assistant plan):
- Patient-friendly or clinical guideline from a reputable body; licence permits use.
- Convert PDF -> clean text; keep source URL/DOI, date, disease, and content type
  (symptoms / causes / treatment / prevention); split into 200-400 word chunks
  with metadata; register PDFs in config/resources.json with SHA-256.
- Knowledge retrieval filters by disease metadata when present.
