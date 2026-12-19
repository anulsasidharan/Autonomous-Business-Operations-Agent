-- Small Supabase seed (the full demo dataset lives in sample_data/*.json and is loaded by scripts/seed.py).
insert into profiles (id, email, full_name, role) values
  ('00000000-0000-4000-8000-000000000001', 'admin@meridian.demo', 'Ava Admin', 'admin'),
  ('00000000-0000-4000-8000-000000000002', 'olivia.ops@meridian.demo', 'Olivia Operator', 'operator'),
  ('00000000-0000-4000-8000-000000000003', 'vic.viewer@meridian.demo', 'Vic Viewer', 'viewer')
on conflict (id) do nothing;

insert into companies (id, name, domain, industry, size_band, region, website, is_existing_customer, crm_id) values
  ('c0000000-0000-4000-8000-000000000001', 'Acme Logistics', 'acmelogistics.com', 'Logistics & Transportation', '201-1000', 'north-america', 'https://acmelogistics.com', false, 'CRM-C-ACME'),
  ('c0000000-0000-4000-8000-000000000002', 'Brightleaf Coffee', 'brightleafcoffee.com', 'Food & Beverage', '11-50', 'north-america', 'https://brightleafcoffee.com', false, 'CRM-C-BRIGHT'),
  ('c0000000-0000-4000-8000-000000000003', 'Northwind Retail', 'northwindretail.com', 'Retail', '201-1000', 'europe', 'https://northwindretail.com', true, 'CRM-C-NORTH')
on conflict (id) do nothing;

insert into contacts (id, company_id, name, email, title, crm_id) values
  ('p0000000-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000001', 'Priya Nair', 'priya.nair@acmelogistics.com', 'VP Operations', 'CRM-P-0001'),
  ('p0000000-0000-4000-8000-000000000003', 'c0000000-0000-4000-8000-000000000002', 'Dan Okafor', 'dan@brightleafcoffee.com', 'Owner', 'CRM-P-0003'),
  ('p0000000-0000-4000-8000-000000000005', 'c0000000-0000-4000-8000-000000000003', 'Sofia Lindqvist', 'sofia.lindqvist@northwindretail.com', 'Head of Data', 'CRM-P-0005')
on conflict (id) do nothing;

insert into emails (id, message_id, from_email, from_name, subject, body, folder, lead_id) values
  ('e0000000-0000-4000-8000-000000000001', '<acme-001@demo.meridian>', 'priya.nair@acmelogistics.com', 'Priya Nair',
   'Evaluating Meridian Analytics + Integrate for 350 users',
   'We are evaluating an analytics and integration platform for roughly 350 users. Could we set up a demo this week? Budget is approved for this quarter.',
   'inbox', '1d000000-0000-4000-8000-000000000001')
on conflict (id) do nothing;

insert into leads (id, contact_id, company_id, email_id, source, status) values
  ('1d000000-0000-4000-8000-000000000001', 'p0000000-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000001', 'e0000000-0000-4000-8000-000000000001', 'email', 'new')
on conflict (id) do nothing;
