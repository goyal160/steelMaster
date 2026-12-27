"""Structural steel receipt tracker. Run: streamlit run app.py"""
import sqlite3
from contextlib import contextmanager
from pathlib import Path
import pandas as pd
import streamlit as st

BASE = Path(__file__).resolve().parent
DB = BASE / 'site_receipts.db'
st.set_page_config(page_title='Steel Receipt Tracker', layout='wide')

@contextmanager
def database():
    con = sqlite3.connect(DB, timeout=30)
    con.execute('PRAGMA foreign_keys=ON')
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def read(sql, params=()):
    with database() as con:
        return pd.read_sql_query(sql, con, params=params)

def initialize():
    with database() as con:
        con.executescript('''
        CREATE TABLE IF NOT EXISTS drawings(drawing_no TEXT PRIMARY KEY,assembly_mark TEXT,description TEXT,revision TEXT,required_qty INTEGER,total_weight_kg REAL);
        CREATE TABLE IF NOT EXISTS lots(lot_no TEXT PRIMARY KEY,vehicle_no TEXT,packing_weight_kg REAL,weighbridge_weight_kg REAL);
        CREATE TABLE IF NOT EXISTS receipts(id INTEGER PRIMARY KEY,lot_no TEXT REFERENCES lots(lot_no),drawing_no TEXT REFERENCES drawings(drawing_no),qty INTEGER CHECK(qty>0),remarks TEXT);
        CREATE TABLE IF NOT EXISTS imirs(id INTEGER PRIMARY KEY,lot_no TEXT REFERENCES lots(lot_no),imir_no TEXT,status TEXT,remarks TEXT);
        CREATE TABLE IF NOT EXISTS import_state(source TEXT PRIMARY KEY,imported_at TEXT DEFAULT CURRENT_TIMESTAMP);
        ''')
        for table, file in [('drawings','drawing_master.csv'),('lots','initial_lots.csv')]:
            if not con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]:
                pd.read_csv(BASE/file, dtype={'lot_no':str,'drawing_no':str}).to_sql(table,con,if_exists='append',index=False)
        # Only seed new databases. Existing receipt databases require an explicit reconciliation.
        if not con.execute('SELECT COUNT(*) FROM receipts').fetchone()[0]:
            df=pd.read_csv(BASE/'historical_receipts.csv',dtype={'lot_no':str,'drawing_no':str})
            con.executemany('INSERT INTO receipts(lot_no,drawing_no,qty,remarks) VALUES(?,?,?,?)',
                            [(x.lot_no,x.drawing_no,int(x.qty),'Imported historical workbook') for x in df.itertuples(index=False)])
            con.execute("INSERT OR IGNORE INTO import_state(source) VALUES('historical_receipts')")

def drawings():
    return read('''SELECT d.*,COALESCE(r.qty,0) received_qty,d.required_qty-COALESCE(r.qty,0) pending_qty,
        CASE WHEN d.required_qty>0 THEN d.total_weight_kg*COALESCE(r.qty,0)/d.required_qty ELSE 0 END received_weight_kg,
        CASE WHEN d.required_qty>0 THEN d.total_weight_kg*(d.required_qty-COALESCE(r.qty,0))/d.required_qty ELSE 0 END pending_weight_kg
        FROM drawings d LEFT JOIN (SELECT drawing_no,SUM(qty) qty FROM receipts GROUP BY drawing_no) r ON d.drawing_no=r.drawing_no''')

def lot_summary():
    return read('''SELECT l.lot_no,l.vehicle_no,l.packing_weight_kg,l.weighbridge_weight_kg,
        COALESCE(SUM(r.qty),0) received_pieces,
        COALESCE(SUM(r.qty*d.total_weight_kg/NULLIF(d.required_qty,0)),0) drawing_received_kg
        FROM lots l LEFT JOIN receipts r ON l.lot_no=r.lot_no LEFT JOIN drawings d ON d.drawing_no=r.drawing_no
        GROUP BY l.lot_no ORDER BY CAST(l.lot_no AS INTEGER)''')

def receipt_details(lot=None):
    sql='''SELECT r.id,r.lot_no,l.vehicle_no,r.drawing_no,d.assembly_mark,d.description,r.qty,
        ROUND(r.qty*d.total_weight_kg/NULLIF(d.required_qty,0),3) drawing_weight_kg,r.remarks
        FROM receipts r JOIN drawings d ON d.drawing_no=r.drawing_no JOIN lots l ON l.lot_no=r.lot_no'''
    return read(sql+' WHERE r.lot_no=? ORDER BY r.id',(lot,)) if lot else read(sql+' ORDER BY r.id')

def export(label,df):
    st.download_button('Download '+label,df.to_csv(index=False).encode('utf-8-sig'),label.lower().replace(' ','_')+'.csv','text/csv')

initialize()
st.title('Structural Steel | Receipt and IMIR Register')
st.caption('Drawing weight is theoretical; packing list and weighbridge weights are separate measures.')
page=st.sidebar.radio('Module',['Dashboard','Lot register','Material receipt','IMIR register','Detailed backup','Historical reconciliation'])
d=drawings(); lots=lot_summary()
if page=='Dashboard':
    a,b,c,e=st.columns(4)
    a.metric('Lots',len(lots));b.metric('Received pieces',f'{d.received_qty.sum():,.0f}')
    c.metric('Received drawing weight',f'{d.received_weight_kg.sum()/1000:,.3f} MT')
    e.metric('Pending drawing weight',f'{d.pending_weight_kg.sum()/1000:,.3f} MT')
    st.metric('Drawing-weight receipt progress',f'{100*d.received_weight_kg.sum()/d.total_weight_kg.sum():.2f}%' if d.total_weight_kg.sum() else '0%')
    st.subheader('Member type summary')
    st.dataframe(d.groupby('description',as_index=False)[['required_qty','received_qty','pending_qty','total_weight_kg','received_weight_kg','pending_weight_kg']].sum(),hide_index=True,use_container_width=True)
    st.subheader('Lot-wise material receipt')
    st.dataframe(lots,hide_index=True,use_container_width=True)
    st.warning('Workbook review: LOT8 detailed sheet shows 201 pieces; OVERALL QUANTITY still shows 209. The imported receipt data uses 201. Review IMIR weights separately.')
elif page=='Lot register':
    st.dataframe(lots,hide_index=True,use_container_width=True)
    with st.form('newlot'):
        lot=st.text_input('Lot number'); vehicle=st.text_input('Vehicle number')
        pack=st.number_input('Packing list weight (kg)',min_value=0.0)
        weigh=st.number_input('Weighbridge weight (kg)',min_value=0.0)
        submit=st.form_submit_button('Save lot')
    if submit:
        try:
            if not lot.strip(): raise ValueError('Lot number is required')
            with database() as con:con.execute('INSERT INTO lots VALUES(?,?,?,?)',(lot.strip(),vehicle,pack,weigh))
            st.rerun()
        except Exception as ex:st.error(str(ex))
elif page=='Material receipt':
    if lots.empty:st.warning('No lots available');st.stop()
    lot=st.selectbox('Lot',lots.lot_no.tolist())
    st.dataframe(receipt_details(lot),hide_index=True,use_container_width=True)
    opts=d.set_index('drawing_no')
    drawing=st.selectbox('Drawing / assembly mark',d.drawing_no.tolist(),format_func=lambda x:f'{opts.loc[x,"assembly_mark"]} | {x}')
    st.info(f'Pending pieces for this drawing: {int(opts.loc[drawing,"pending_qty"])}')
    with st.form('newreceipt'):
        qty=st.number_input('Newly received pieces',min_value=1,step=1)
        remarks=st.text_input('Remarks');submit=st.form_submit_button('Record receipt')
    if submit:
        try:
            with database() as con:
                con.execute('BEGIN IMMEDIATE')
                remaining=con.execute('''SELECT d.required_qty-COALESCE((SELECT SUM(qty) FROM receipts WHERE drawing_no=d.drawing_no),0) FROM drawings d WHERE d.drawing_no=?''',(drawing,)).fetchone()[0]
                if qty>remaining:raise ValueError(f'Only {remaining} pieces remain')
                con.execute('INSERT INTO receipts(lot_no,drawing_no,qty,remarks) VALUES(?,?,?,?)',(lot,drawing,int(qty),remarks))
            st.rerun()
        except Exception as ex:st.error(str(ex))
elif page=='IMIR register':
    im=read('SELECT * FROM imirs ORDER BY id DESC')
    st.dataframe(im,hide_index=True,use_container_width=True)
    with st.form('imir'):
        lot=st.selectbox('Lot',lots.lot_no.tolist()); number=st.text_input('IMIR number')
        status=st.selectbox('Status',['Submitted','Under inspection','Accepted','Partially accepted','Rejected','Closed'])
        remarks=st.text_area('Remarks');submit=st.form_submit_button('Save IMIR')
    if submit:
        if not number.strip():st.error('IMIR number required')
        else:
            with database() as con:con.execute('INSERT INTO imirs(lot_no,imir_no,status,remarks) VALUES(?,?,?,?)',(lot,number.strip(),status,remarks))
            st.rerun()
    st.subheader('Inspection / IRN references from workbook')
    st.dataframe(pd.read_csv(BASE/'inspection_references.csv'),hide_index=True,use_container_width=True)
elif page=='Detailed backup':
    for name,frame in [('Drawing summary',d),('Lot summary',lots),('Receipt details',receipt_details()),('IMIR register',read('SELECT * FROM imirs'))]:
        st.subheader(name);st.dataframe(frame,hide_index=True,use_container_width=True);export(name,frame)
else:
    st.subheader('Reconcile historical workbook snapshot')
    st.warning('This action replaces ONLY receipts marked as historical workbook imports. It does not delete manually entered receipts. Back up your database first.')
    st.dataframe(pd.read_csv(BASE/'historical_receipts.csv'),hide_index=True,use_container_width=True)
    confirm=st.checkbox('I have backed up the database and reviewed the updated receipt snapshot')
    if st.button('Replace imported historical receipts',disabled=not confirm):
        try:
            hist=pd.read_csv(BASE/'historical_receipts.csv',dtype={'lot_no':str,'drawing_no':str})
            with database() as con:
                con.execute('BEGIN IMMEDIATE')
                con.execute("DELETE FROM receipts WHERE remarks='Imported historical workbook'")
                con.executemany('INSERT INTO receipts(lot_no,drawing_no,qty,remarks) VALUES(?,?,?,?)',[(x.lot_no,x.drawing_no,int(x.qty),'Imported historical workbook') for x in hist.itertuples(index=False)])
                bad=con.execute('''SELECT d.drawing_no FROM drawings d JOIN receipts r ON d.drawing_no=r.drawing_no GROUP BY d.drawing_no HAVING SUM(r.qty)>d.required_qty''').fetchall()
                if bad:raise ValueError(f'Reconciliation would exceed drawing requirements for {len(bad)} drawings')
            st.success('Historical snapshot replaced');st.rerun()
        except Exception as ex:st.error(str(ex))
