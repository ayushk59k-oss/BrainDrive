# BrainDrive

Offline, rule-based file intelligence. Scan a folder, preview an organized
`Year / Category / Month` layout, then move with undo.

**Live site:** [https://ayushk59k-oss.github.io/BrainDrive/](https://ayushk59k-oss.github.io/BrainDrive/)

The public website is static HTML in [`docs/`](docs/). GitHub Pages publishes it
on every push to `main`.

## Enable the live site (one-time)

1. Merge this change into `main`.
2. Open **Settings → Pages**.
3. Under **Build and deployment → Source**, choose **GitHub Actions**.
4. Wait for the **Deploy BrainDrive site to GitHub Pages** workflow, then open
   https://ayushk59k-oss.github.io/BrainDrive/

If you prefer branch publishing instead of Actions: set Source to **Deploy from
a branch**, Branch `main`, folder `/docs`.

## Desktop app

The Windows desktop app lives on branch
[`cursor/braindrive-v1-9896`](https://github.com/ayushk59k-oss/BrainDrive/tree/cursor/braindrive-v1-9896)
and pull request [#1](https://github.com/ayushk59k-oss/BrainDrive/pull/1).

```bash
cd BrainDrive
pip install -r requirements.txt
python app.py
```
