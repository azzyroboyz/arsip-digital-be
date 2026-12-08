# Backend Arsip Digital Instansi

REST API Django + DRF untuk pengelolaan arsip digital instansi.

## Fitur (10)

1. Autentikasi JWT & peran pengguna (admin, arsiparis, staf)
2. Kategori arsip bertingkat (induk–anak)
3. CRUD arsip lengkap dengan metadata & klasifikasi keamanan
4. Unggah/unduh berkas digital + verifikasi checksum SHA-256
5. Pencarian, filter, pengurutan, dan paginasi lanjutan
6. Alur peminjaman: ajukan → setujui/tolak → kembalikan + deteksi terlambat
7. Jadwal retensi & daftar arsip siap pemusnahan
8. Jejak audit semua aktivitas
9. Dashboard statistik (status, klasifikasi, kategori, tren 6 bulan)
10. Ekspor laporan CSV + notifikasi dalam aplikasi

## Dokumentasi API

- Swagger UI: `http://127.0.0.1:8003/api/docs/`
- Skema OpenAPI: `http://127.0.0.1:8003/api/schema/`
- Redoc: `http://127.0.0.1:8003/api/redoc/`

Setiap endpoint utama punya **contoh request** dan **contoh response** lengkap di Swagger.

## Menjalankan

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

export DB_NAME=arsip_digital DB_USER=postgres DB_PASSWORD=postgres DB_HOST=127.0.0.1 DB_PORT=5432

python manage.py migrate
python manage.py seed_data
python manage.py runserver 0.0.0.0:8003
```

Akun demo:

| Username | Password | Peran |
|---|---|---|
| `admin` | `Admin12345!` | Administrator |
| `arsiparis` | `Arsip12345!` | Arsiparis |
| `staf` | `Staf12345!` | Staf |

## Tes

```bash
python manage.py test
```

## Variabel lingkungan

| Variabel | Default | Keterangan |
|---|---|---|
| `DB_NAME` | `arsip_digital` | Nama database PostgreSQL |
| `DB_USER` | `postgres` | User database |
| `DB_PASSWORD` | `postgres` | Password database |
| `DB_HOST` | `127.0.0.1` | Host database |
| `DB_PORT` | `5432` | Port database |
| `DJANGO_SECRET_KEY` | dev key | Ganti di produksi |
| `DJANGO_DEBUG` | `1` | `0` untuk produksi |
| `DJANGO_ALLOWED_HOSTS` | `*` | Pisahkan dengan koma |
| `TOKEN_EXPIRY_HOURS` | `12` | Masa berlaku access token |