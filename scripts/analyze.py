"""Rebuild Zippto Night Owl analysis exports.
Run from the project root: python scripts/analyze.py
Optional: python scripts/analyze.py --input data --output data
"""
import argparse, json
from pathlib import Path
import numpy as np
import pandas as pd

p = argparse.ArgumentParser()
p.add_argument('--input', default='data', help='Folder containing raw CSV/JSON inputs')
p.add_argument('--output', default='data', help='Folder for cleaned and aggregated exports')
a = p.parse_args()
I, O = Path(a.input), Path(a.output)
O.mkdir(parents=True, exist_ok=True)

raw = pd.read_csv(I/'orders.csv')
ts = raw['created_at'].astype(str)
is_utc = ts.str.endswith('Z')
raw['ts_ist'] = pd.to_datetime(ts.str.replace('Z', '', regex=False), format='mixed') + pd.to_timedelta(is_utc.astype(int)*330, unit='m')
city_map = {'bombay':'Mumbai','mumbai':'Mumbai','bangalore':'Bengaluru','bengaluru':'Bengaluru','blr':'Bengaluru','gurgaon':'Gurugram','gurugram':'Gurugram','hyd':'Hyderabad','hyderabad':'Hyderabad'}
raw['city_clean'] = raw['city'].astype(str).str.strip().str.lower().map(city_map)
raw['priority'] = raw['source_system'].map({'app':0,'legacy_pos':1})
dedup = raw.sort_values('priority').drop_duplicates('order_id', keep='first').copy()
dedup.drop(columns='priority').to_csv(O/'deduplicated_raw.csv', index=False)

orders = dedup[(dedup.status == 'DELIVERED') & (~dedup.is_test)].copy()
orders['hour'] = orders.ts_ist.dt.hour
orders['night'] = orders.hour.lt(4)
orders['date'] = orders.ts_ist.dt.normalize()
orders.to_csv(O/'cleaned_delivered_orders.csv', index=False)
launch = pd.Timestamp('2026-09-28 00:00:00')
since = orders[orders.ts_ist >= launch].copy()
since['week'] = ((since.ts_ist.dt.normalize()-launch).dt.days//7)+1
since['date'] = since.ts_ist.dt.normalize()

cost = json.load(open(I/'cost_sheet.json'))
rider = pd.read_csv(I/'cost_rider_by_hour.csv').set_index('hour')['rider_cost_per_order']
since['net_revenue'] = cost['gross_margin_on_goods']*(since.gmv-since.discount)+since.delivery_fee
since['rider_cost'] = since.hour.map(rider)
since['packaging_cost'] = cost['packaging_cost_per_order']
since['variable_contribution'] = since.net_revenue-since.rider_cost-since.packaging_cost
since.to_csv(O/'since_launch_orders.csv', index=False)

refunds = dedup[dedup.status == 'REFUNDED'].copy()
refunds['base_order_id'] = refunds.order_id.str.replace(r'-R$', '', regex=True)
refunds = refunds.merge(orders[['order_id','ts_ist','city_clean']], left_on='base_order_id', right_on='order_id', how='inner', suffixes=('','_original'))
refunds['hour'] = refunds.ts_ist.dt.hour
refunds['night'] = refunds.hour.lt(4)
refunds.to_csv(O/'linked_refunds.csv', index=False)
refunds_since = refunds[refunds.ts_ist >= launch].copy()

stores = pd.read_csv(I/'stores.csv')
stores['city_clean'] = stores.city.astype(str).str.strip().str.lower().map(city_map)
stores['night_enabled'] = stores.night_enabled.astype(bool)
end_date = since.ts_ist.max().normalize()
calendar_nights = (end_date-launch.normalize()).days+1
night_fixed_total = int(stores.night_enabled.sum())*calendar_nights*cost['night_store_cost_per_store_per_night_inr']

city_rows=[]
for city, g in since.groupby('city_clean'):
    refund_gmv = refunds_since.loc[refunds_since.city_clean == city, 'gmv'].sum()
    city_rows.append({'city':city,'gross_gmv':g.gmv.sum(),'refund_gmv':-refund_gmv,'net_gmv':g.gmv.sum()+refund_gmv,'orders':len(g)})
city_gmv = pd.DataFrame(city_rows).sort_values('net_gmv', ascending=False)
city_gmv.to_csv(O/'city_net_gmv.csv', index=False)

margin_rows=[]
for (city, night), g in since.groupby(['city_clean','night']):
    enabled = int(stores[(stores.city_clean == city) & stores.night_enabled].shape[0])
    fixed = enabled*calendar_nights*cost['night_store_cost_per_store_per_night_inr'] if night else 0
    margin_rows.append({'city':city,'hour_band':'Night' if night else 'Day','orders':len(g),'variable_contribution_total':g.variable_contribution.sum(),'fixed_night_store_cost':fixed,'contribution_margin_per_order':(g.variable_contribution.sum()-fixed)/len(g)})
city_band_margin = pd.DataFrame(margin_rows)
city_band_margin.to_csv(O/'city_hourband_margin.csv', index=False)

refund_rows=[]
for night, g in since.groupby('night'):
    refunded = refunds_since.loc[refunds_since.night == night, 'gmv'].sum()
    refund_rows.append({'hour_band':'Night' if night else 'Day','gross_gmv':g.gmv.sum(),'refunded_gmv':-refunded,'refund_rate_pct':100*(-refunded)/g.gmv.sum()})
pd.DataFrame(refund_rows).to_csv(O/'refund_rates.csv', index=False)

experiment = pd.read_csv(I/'experiment_assignment.csv')
night_orders = since[since.night].copy()
night_counts = night_orders.groupby('customer_id').size().rename('night_orders')
user_exp = experiment.merge(night_counts, left_on='customer_id', right_index=True, how='left')
user_exp['night_orders'] = user_exp.night_orders.fillna(0).astype(int)
order_exp = night_orders.merge(experiment, on='customer_id', how='left')
exp_rows=[]
for group, g in user_exp.groupby('experiment_group'):
    og = order_exp[order_exp.experiment_group == group]
    exp_rows.append({'experiment_group':group,'assigned_users':len(g),'night_orders':int(g.night_orders.sum()),'night_orders_per_assigned_user':g.night_orders.mean(),'night_converters':int((g.night_orders>0).sum()),'night_conversion_pct':100*(g.night_orders>0).mean(),'night_aov':og.gmv.mean(),'variable_cm_per_night_order':og.variable_contribution.mean(),'variable_cm_per_assigned_user':og.variable_contribution.sum()/len(g)})
exp_summary = pd.DataFrame(exp_rows)
exp_summary.to_csv(O/'experiment_summary.csv', index=False)

weekly = order_exp.assign(week=((order_exp.ts_ist.dt.normalize()-launch).dt.days//7)+1).groupby(['week','experiment_group']).size().unstack(fill_value=0).reset_index()
for group in ['free_delivery','control']:
    weekly[group+'_per_user'] = weekly[group]/len(user_exp[user_exp.experiment_group == group])
weekly['lift_pct'] = 100*(weekly.free_delivery_per_user/weekly.control_per_user-1)
weekly.to_csv(O/'weekly_experiment.csv', index=False)

results = {
 'raw_rows':len(raw),'deduplicated_rows':len(dedup),'duplicate_rows_removed':len(raw)-len(dedup),
 'utc_stamped_raw_rows':int(is_utc.sum()),'test_rows_after_dedup':int(dedup.is_test.sum()),
 'clean_delivered_orders':len(orders),'since_launch_orders':len(since),'since_launch_night_orders':int(since.night.sum()),
 'night_order_share_pct':100*since.night.mean(),'night_aov':since.loc[since.night,'gmv'].mean(),'day_aov':since.loc[~since.night,'gmv'].mean(),
 'night_on_time_pct':100*(since.loc[since.night,'delivered_minutes']<=since.loc[since.night,'promised_minutes']).mean(),
 'day_on_time_pct':100*(since.loc[~since.night,'delivered_minutes']<=since.loc[~since.night,'promised_minutes']).mean(),
 'night_cm_per_order':(night_orders.variable_contribution.sum()-night_fixed_total)/len(night_orders),
 'day_cm_per_order':since.loc[~since.night,'variable_contribution'].mean(),
 'night_fixed_store_cost_total':night_fixed_total,'calendar_nights':calendar_nights,'night_enabled_stores':int(stores.night_enabled.sum()),
 'night_repeat_customers':int(night_counts.size),'night_repeat_customers_2plus':int((night_counts>=2).sum()),
 'night_repeat_rate_pct':100*(night_counts>=2).mean(),
 'city_net_gmv':city_gmv.to_dict('records'),'city_hourband_margin':city_band_margin.to_dict('records'),
 'refund_rates':refund_rows,'experiment_summary':exp_rows,'weekly_experiment':weekly.to_dict('records')
}
json.dump(results, open(O/'analysis_results.json','w'), indent=2, default=float)
print(json.dumps(results, indent=2, default=float))
