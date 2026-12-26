Install: pip install -r requirements.txt
Run: streamlit run app.py
Place the three CSV files alongside app.py. Historical receipts import only if receipts table is empty; back up any existing site_receipts.db first. If existing manual receipt data is present, reconcile it before importing the historical snapshot. Drawing weight = total drawing weight x received pieces / required pieces.
