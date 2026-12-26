import streamlit as st
import pandas as pd
import plotly.express as px
from pathlib import Path
st.set_page_config(page_title='Zippto Night Owl',layout='wide')
st.title('Zippto Night Owl | Night delivery economics')
D=Path(__file__).parent/'data'
df=pd.read_csv(D/'since_launch_orders.csv.gz',parse_dates=['ts_ist'],compression='gzip')
exp=pd.read_csv(D/'experiment_assignment.csv')
df=df.merge(exp[['customer_id','experiment_group']],on='customer_id',how='left')
df['hour_band']=df['night'].map({True:'Night (00:00–03:59)',False:'Day'})
df['week']=df['week'].astype(int)
# Costs / fixed cost are sourced from the provided files and applied in analysis exports.
cm=pd.read_csv(D/'city_hourband_margin.csv')
city_opts=['All']+sorted(df.city_clean.dropna().unique().tolist())
city=st.sidebar.selectbox('City',city_opts)
band=st.sidebar.multiselect('Hour band',df.hour_band.unique().tolist(),default=df.hour_band.unique().tolist())
weeks=sorted(df.week.unique().tolist()); selected=st.sidebar.slider('Week range',min_value=min(weeks),max_value=max(weeks),value=(min(weeks),max(weeks)))
groups=['All']+sorted(df.experiment_group.dropna().unique().tolist()); group=st.sidebar.selectbox('Experiment group',groups)
x=df[df.hour_band.isin(band)&df.week.between(*selected)].copy()
if city!='All': x=x[x.city_clean==city]
if group!='All': x=x[x.experiment_group==group]
# For filtered views, show variable contribution; full night fixed cost is shown in the city/hourband margin table.
x['net_revenue']=.22*(x.gmv-x.discount)+x.delivery_fee
rider=pd.read_csv(D/'cost_rider_by_hour.csv') if (D/'cost_rider_by_hour.csv').exists() else None
if rider is not None: x=x.merge(rider,on='hour',how='left'); x['variable_cm']=x.net_revenue-x.rider_cost_per_order-7
else: x['variable_cm']=x.net_revenue-7
night_fixed_cm=cm.copy()
if city!='All': night_fixed_cm=night_fixed_cm[night_fixed_cm.city==city]
night_fixed_cm=night_fixed_cm[night_fixed_cm.hour_band.str.startswith('Night')]
# Fully loaded night-store cost is charged only when all experiment groups are shown.
fixed_cost=0
if any(v.startswith('Night') for v in band) and group=='All' and len(x):
    store_df=pd.read_csv(D/'stores.csv')
    enabled=store_df[store_df.night_enabled.astype(bool)]
    if city!='All': enabled=enabled[enabled.city==city]
    selected_nights=(selected[1]-selected[0]+1)*7
    fixed_cost=len(enabled)*selected_nights*2300
cm_per_order=(x.variable_cm.sum()-fixed_cost)/len(x) if len(x) else 0
cm_label='Fully loaded CM/order' if group=='All' else 'Variable CM/order'
# Headline metrics
night_x=x[x.night.astype(bool)]
repeat_counts=night_x.groupby('customer_id').size()
repeat_rate=100*(repeat_counts.ge(2).mean()) if len(repeat_counts) else 0
c1,c2,c3,c4,c5,c6=st.columns(6)
c1.metric('Orders',f'{len(x):,}')
c2.metric('GMV',f'INR {x.gmv.sum():,.0f}')
c3.metric('AOV',f'INR {x.gmv.mean():,.2f}' if len(x) else '—')
c4.metric(cm_label,f'INR {cm_per_order:,.2f}' if len(x) else '—')
c5.metric('On-time',f'{100*(x.delivered_minutes<=x.promised_minutes).mean():.1f}%' if len(x) else '—')
c6.metric('Night repeat rate',f'{repeat_rate:.1f}%')
st.caption('Night fixed store cost is a period-level cost. Use the Unit economics table below for fully loaded night CM, including zero-order store-nights.')
left,right=st.columns(2)
with left:
 st.subheader('Orders and GMV by week')
 weekly=x.groupby('week',as_index=False).agg(orders=('order_id','count'),gmv=('gmv','sum'))
 if len(weekly): st.plotly_chart(px.bar(weekly,x='week',y='orders',hover_data=['gmv']),use_container_width=True)
with right:
 st.subheader('Orders by hour')
 hourly=x.groupby('hour',as_index=False).agg(orders=('order_id','count'),gmv=('gmv','sum'))
 if len(hourly): st.plotly_chart(px.bar(hourly,x='hour',y='orders',hover_data=['gmv']),use_container_width=True)
st.subheader('Unit economics by city and hour band')
show=cm.copy()
if city!='All': show=show[show.city==city]
st.dataframe(show,use_container_width=True,hide_index=True)
st.subheader('Experiment group readout')
ex=pd.read_csv(D/'experiment_summary.csv')
st.dataframe(ex,use_container_width=True,hide_index=True)
weekly_exp=pd.read_csv(D/'weekly_experiment.csv')
st.plotly_chart(px.line(weekly_exp,x='week',y=['free_delivery_per_user','control_per_user'],markers=True,title='Night orders per assigned user by week'),use_container_width=True)
st.subheader('Order drill-down')
cols=['order_id','customer_id','city_clean','ts_ist','hour','hour_band','gmv','discount','delivery_fee','promised_minutes','delivered_minutes','experiment_group']
st.dataframe(x[cols].sort_values('ts_ist',ascending=False),use_container_width=True,hide_index=True)
