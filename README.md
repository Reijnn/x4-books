# x4-books

Put an e-book in a folder, and a few minutes later you can download it on your Xteink reader over Wi-Fi, made to fit its screen. It works with the X3, X4, X4 Classic and X4 Pro.

```
your books  >  optimizer  >  copies for your screen  >  Kavita  >  reader with CrossPoint
```

- **The optimizer** looks for new books every minute and makes a copy: images fit the screen and are gray, and long chapters are split to save memory. The cover stays in color for Kavita. Your original books are never changed.
- **[Kavita](https://www.kavitareader.com)** offers the copies as a catalog (OPDS).
- **[CrossPoint Reader](https://github.com/crosspoint-reader/crosspoint-reader)** on the reader opens that catalog.

Only EPUB files without copy protection (DRM) work. Tested with the X4 only. The S4 runs Android and is not supported.

## Which reader

Set `DEVICE` in `.env`:

| Reader | `DEVICE` | Screen |
|---|---|---|
| X4, X4 Classic, X4 Pro | `X4` (the default) | 480x800 |
| X3 | `X3` | 528x792 |

All copies are made for one screen. After changing it, run `docker compose up -d`. The copies are then made again, and you have to download books you already have on the reader once more.

CrossPoint has a separate download for each model. Take the one for yours.

## Install

You need a computer that is always on, with [Docker](https://docs.docker.com/get-docker/), and a reader with CrossPoint.

1. Download this project and open its folder in a terminal.
2. Make an empty folder for the copies.
3. Run `cp .env.example .env`, open `.env` and fill in your two folders and your reader. Check the numbers below them too.
4. Run `docker compose up -d`.

See what the optimizer does with `docker compose logs -f optimizer`.

## Kavita

1. Open `http://<address of your computer>:5000` and create your account. Do this right away: the first account is the administrator.
2. Add a library with type **Book** and folder `/books`.
3. Go to **Settings > Tasks > Library Scan**, choose **Custom** and enter `*/15 * * * *`. Without this, Kavita can miss a new book by an author you already have until the next day.
4. In your account settings, open **Auth Keys / OPDS** and copy the **OPDS URL**. Keep it private: it works like a password. It has to start with the address of your computer, not with `localhost`.

## Your reader

1. On the reader, open **File Transfer** and join your Wi-Fi.
2. In your browser, open `http://crosspoint.local/settings`.
3. Under **OPDS Servers**, add a server and paste the address. Leave the user name and password empty.
4. On the reader, open **OPDS Browser** and pick a book.

## Good to know

- Books you delete or replace are also deleted or replaced in the copies.
- If a book cannot be optimized, or takes more than 5 minutes or too much memory, the copy is the original file.
- Keep Kavita on your home network. Do not open its port to the internet.
- After downloading a new version of this project, run `docker compose up -d --build`.
- Tests: `docker compose run --rm optimizer python test_sync.py`

## Credits

The optimizing itself is the work of the [CrossPoint project](https://github.com/crosspoint-reader/calibre-plugins), based on the work of [zgredex](https://github.com/zgredex). `optimizer/crosspoint` holds files from their Calibre plugin (commit 6eefd7a, MIT license), with two small fixes marked `local fix`. This project is not part of CrossPoint, Kavita or Xteink.
