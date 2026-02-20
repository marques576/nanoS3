# nanoS3 
A minimalist S3-compatible object store in pure Python.
No dependencies beyond the standard library.

Supports: PUT, GET, DELETE, LIST (HEAD) on /bucket/key paths.
Objects are stored on the local filesystem under ./data/



Usage (curl):

| Operation | Command | Response |
|---|---|---|
| **Create bucket** | `curl -X PUT localhost:9000/mybucket` | `200` with `Location` header |
| **Upload object** | `curl -X PUT -H "Content-Type: text/plain" -d 'hello' localhost:9000/mybucket/greet.txt` | `200` with `ETag` header |
| **Download object** | `curl localhost:9000/mybucket/greet.txt` | Object body |
| **List buckets** | `curl localhost:9000/` | `<ListAllMyBucketsResult>` XML |
| **List objects** | `curl localhost:9000/mybucket` | `<ListBucketResult>` XML |
| **Check existence** | `curl -I localhost:9000/mybucket/greet.txt` | `200` or `404` with metadata headers |
| **Delete object** | `curl -X DELETE localhost:9000/mybucket/greet.txt` | `204 No Content` |
| **Delete bucket** | `curl -X DELETE localhost:9000/mybucket` | `204 No Content` (must be empty) |