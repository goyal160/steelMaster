import streamlit as st
import sqlite3,pandas as pd
st.set_page_config(layout="wide",page_title="Fabrication Receipt Tracker")
c=sqlite3.connect("site_receipts.db")
c.executescript("""CREATE TABLE IF NOT EXISTS drawings(drawing_no TEXT PRIMARY KEY,assembly_mark TEXT,description TEXT,revision TEXT,required_qty INTEGER,total_weight_kg REAL);CREATE TABLE IF NOT EXISTS lots(lot_no TEXT PRIMARY KEY,vehicle_no TEXT,packing_weight_kg REAL,weighbridge_weight_kg REAL);CREATE TABLE IF NOT EXISTS receipts(id INTEGER PRIMARY KEY,lot_no TEXT REFERENCES lots(lot_no),drawing_no TEXT REFERENCES drawings(drawing_no),qty INTEGER CHECK(qty>0),remarks TEXT);CREATE TABLE IF NOT EXISTS imirs(id INTEGER PRIMARY KEY,lot_no TEXT REFERENCES lots(lot_no),imir_no TEXT,status TEXT,remarks TEXT);""")
if c.execute("SELECT COUNT(*) FROM drawings").fetchone()[0]==0: pd.read_csv('drawing_master.csv').to_sql('drawings',c,if_exists='append',index=False)
if c.execute("SELECT COUNT(*) FROM lots").fetchone()[0]==0: pd.read_csv('initial_lots.csv',dtype={'lot_no':str}).to_sql('lots',c,if_exists='append',index=False)
if c.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 0:
    history = pd.read_csv('historical_receipts.csv', dtype={'lot_no': str, 'drawing_no': str})
    c.executemany('INSERT INTO receipts(lot_no,drawing_no,qty,remarks) VALUES(?,?,?,?)', [(str(r.lot_no),str(r.drawing_no),int(r.qty),'Historical workbook import') for r in history.itertuples(index=False)])
c.commit()
def q(sql):return pd.read_sql_query(sql,c)
st.title('Structural Steel | Receipt and IMIR Register')
page=st.sidebar.radio('Module',['Dashboard','Lot entry','Material receipt','IMIR entry','Detailed backup'])
d=q("""SELECT d.*,COALESCE(r.received_qty,0) received_qty,
d.required_qty-COALESCE(r.received_qty,0) balance_qty,
CASE WHEN d.required_qty>0 THEN d.total_weight_kg*COALESCE(r.received_qty,0)/d.required_qty ELSE 0 END received_weight_kg,
CASE WHEN d.required_qty>0 THEN d.total_weight_kg*(d.required_qty-COALESCE(r.received_qty,0))/d.required_qty ELSE 0 END pending_weight_kg
FROM drawings d LEFT JOIN (SELECT drawing_no,SUM(qty) received_qty FROM receipts GROUP BY drawing_no) r ON r.drawing_no=d.drawing_no""")
l=q('SELECT * FROM lots')
if page=='Dashboard':
 a,b,e,f=st.columns(4)
 a.metric('Drawings',len(d));b.metric('Lots received',len(l));e.metric('Received pieces',int(d.received_qty.sum()));f.metric('Pending pieces',int(d.balance_qty.sum()))
 a,b,e,f=st.columns(4)
 a.metric('Total',f'{d.total_weight_kg.sum()/1000:,.3f} MT')
 b.metric('Received',f'{d.received_weight_kg.sum()/1000:,.3f} MT')
 e.metric('Pending',f'{d.pending_weight_kg.sum()/1000:,.3f} MT')
 f.metric('Receipt Percentage',f'{100*d.received_weight_kg.sum()/d.total_weight_kg.sum():.2f}%' if d.total_weight_kg.sum() else '0%')
 st.dataframe(d.groupby('description',as_index=False)[['required_qty','received_qty','balance_qty','total_weight_kg','received_weight_kg','pending_weight_kg']].sum(),hide_index=True,use_container_width=True)
 st.subheader('Lot-wise drawing-based receipt weight')
 st.dataframe(q("""SELECT l.lot_no,l.vehicle_no,l.packing_weight_kg,l.weighbridge_weight_kg,
 COALESCE(SUM(r.qty),0) received_pieces,
 COALESCE(SUM(r.qty*d.total_weight_kg/NULLIF(d.required_qty,0)),0) received_drawing_weight_kg
 FROM lots l LEFT JOIN receipts r ON l.lot_no=r.lot_no
 LEFT JOIN drawings d ON r.drawing_no=d.drawing_no GROUP BY l.lot_no ORDER BY CAST(l.lot_no AS INTEGER)"""),hide_index=True,use_container_width=True)
elif page=='Lot entry':
 st.dataframe(l,hide_index=True,use_container_width=True)
 with st.form('lot'):
  lot=st.text_input('Lot number');vehicle=st.text_input('Vehicle number');pack=st.number_input('Packing list weight kg',min_value=0.);weigh=st.number_input('Weighbridge weight kg',min_value=0.);save=st.form_submit_button('Save')
 if save:
  try:
   if not lot.strip():raise ValueError('Lot number required')
   c.execute('INSERT INTO lots VALUES(?,?,?,?)',(lot.strip(),vehicle,pack,weigh));c.commit();st.rerun()
  except Exception as ex:st.error(str(ex))
elif page=='Material receipt':
 lot=st.selectbox('Lot number',l.lot_no.tolist());choice=st.selectbox('Assembly / drawing',d.drawing_no.tolist(),format_func=lambda x: x+' | '+str(d.set_index('drawing_no').loc[x,'assembly_mark']))
 st.dataframe(q('SELECT * FROM receipts WHERE lot_no='+"'"+lot.replace("'","''")+"'"),hide_index=True)
 with st.form('receipt'):
  qty=st.number_input('Received pieces',min_value=1,step=1);remarks=st.text_input('Remarks');save=st.form_submit_button('Save receipt')
 if save:
  balance=int(d.set_index('drawing_no').loc[choice,'balance_qty'])
  if qty>balance:st.error(f'Quantity exceeds pending balance {balance}')
  else:
   c.execute('INSERT INTO receipts(lot_no,drawing_no,qty,remarks) VALUES(?,?,?,?)',(lot,choice,qty,remarks));c.commit();st.rerun()
elif page=='IMIR entry':
 st.dataframe(q('SELECT * FROM imirs'),hide_index=True,use_container_width=True)
 with st.form('imir'):
  lot=st.selectbox('Lot number',l.lot_no.tolist());imir=st.text_input('IMIR number');status=st.selectbox('Status',['Submitted','Under inspection','Accepted','Partially accepted','Rejected','Closed']);remarks=st.text_input('Remarks');save=st.form_submit_button('Save IMIR')
 if save:
  if not imir.strip():st.error('IMIR number required')
  else:c.execute('INSERT INTO imirs(lot_no,imir_no,status,remarks) VALUES(?,?,?,?)',(lot,imir,status,remarks));c.commit();st.rerun()
else:
 st.subheader('Drawing-wise position');st.dataframe(d,hide_index=True,use_container_width=True)
 for name,df in [('drawing_summary',d),('lots',l),('receipts',q('SELECT r.*,d.assembly_mark,d.description FROM receipts r JOIN drawings d ON d.drawing_no=r.drawing_no')),('imirs',q('SELECT * FROM imirs'))]:
  st.download_button('Download '+name,df.to_csv(index=False).encode(),name+'.csv','text/csv')
