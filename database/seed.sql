INSERT OR IGNORE INTO users (id, name, email, role, created_at) VALUES
(1, 'Aarav Admin', 'admin@clouddesk.local', 'ADMIN', '2026-06-01 09:00:00'),
(2, 'Meera Manager', 'manager@clouddesk.local', 'MANAGER', '2026-06-01 09:05:00'),
(3, 'Rohan Staff', 'staff@clouddesk.local', 'STAFF', '2026-06-01 09:10:00'),
(4, 'Executive User', 'executive@clouddesk.local', 'EXECUTIVE', '2026-06-01 09:15:00'),
(5, 'Nisha Operations', 'nisha.ops@clouddesk.local', 'STAFF', '2026-06-02 10:20:00'),
(6, 'Kabir Service Lead', 'kabir.lead@clouddesk.local', 'MANAGER', '2026-06-02 11:10:00');

INSERT OR IGNORE INTO tickets
(id, title, description, priority, status, assigned_to, created_by, department, category, sla_met, resolution_hours, created_at, updated_at)
VALUES
(1, 'VPN access issue', 'Remote users cannot connect to VPN from two operational cities.', 'HIGH', 'OPEN', 3, 2, 'Network Operations', 'Incident', 1, NULL, '2026-06-14 09:20:00', '2026-06-18 09:30:00'),
(2, 'Laptop replacement approval', 'Damaged laptop requires manager approval and asset team fulfillment.', 'MEDIUM', 'PENDING_APPROVAL', 5, 2, 'End User Computing', 'Service Request', 1, NULL, '2026-06-15 11:05:00', '2026-06-18 10:15:00'),
(3, 'Email delivery delay', 'Multiple departments reported delayed email delivery.', 'CRITICAL', 'IN_PROGRESS', 3, 1, 'Messaging', 'Major Incident', 0, NULL, '2026-06-18 08:10:00', '2026-06-18 11:20:00'),
(4, 'New employee onboarding', 'Provision mail, VPN, ticket portal, and asset access for joining batch.', 'LOW', 'RESOLVED', 5, 2, 'Identity Access', 'Service Request', 1, 5.5, '2026-06-12 14:00:00', '2026-06-13 10:30:00'),
(5, 'Database backup validation', 'Verify daily backup success and restore readiness for ITSM records.', 'HIGH', 'RESOLVED', 3, 1, 'Cloud Platform', 'Maintenance', 1, 3.0, '2026-06-10 16:30:00', '2026-06-10 19:30:00'),
(6, 'Printer queue outage', 'Regional office print queue unavailable after patching.', 'MEDIUM', 'CLOSED', 5, 2, 'Workplace Services', 'Incident', 1, 8.0, '2026-06-09 10:00:00', '2026-06-09 18:00:00'),
(7, 'Firewall rule review', 'Quarterly review of administrative access rules and exposed ports.', 'MEDIUM', 'IN_PROGRESS', 3, 1, 'Security', 'Compliance', 1, NULL, '2026-06-17 13:45:00', '2026-06-18 12:00:00'),
(8, 'SLA dashboard request', 'Executive team needs weekly SLA and incident trend dashboard.', 'LOW', 'OPEN', 5, 4, 'Analytics', 'Reporting', 1, NULL, '2026-06-18 09:40:00', '2026-06-18 09:45:00');

UPDATE tickets SET reopened_count = 1 WHERE id = 1;
UPDATE tickets SET reopened_count = 2 WHERE id = 3;

INSERT OR IGNORE INTO workflow_approvals
(id, ticket_id, approver_id, approval_status, comments, created_at)
VALUES
(1, 2, 2, 'PENDING', 'Waiting for manager approval and asset stock confirmation.', '2026-06-18 10:20:00'),
(2, 5, 1, 'APPROVED', 'Backup restore test accepted for weekly compliance report.', '2026-06-10 19:20:00'),
(3, 8, 6, 'PENDING', 'Analytics dashboard scope under review.', '2026-06-18 09:50:00');

INSERT OR IGNORE INTO audit_logs
(id, user_id, action, entity_type, entity_id, created_at)
VALUES
(1, 1, 'Created CloudDesk production architecture baseline', 'architecture', 1, '2026-06-01 12:00:00'),
(2, 2, 'Submitted laptop replacement approval', 'ticket', 2, '2026-06-15 11:05:00'),
(3, 3, 'Updated email delivery incident status', 'ticket', 3, '2026-06-18 11:20:00'),
(4, 1, 'Validated database backup recovery', 'backup', 5, '2026-06-10 19:30:00');

INSERT OR IGNORE INTO cost_estimates
(id, service, tier, monthly_cost_usd, notes)
VALUES
(1, 'EC2 Linux', 'Demo t3.micro', 8.00, 'Single app server estimate before free-tier adjustments'),
(2, 'EBS gp3', '20 GB', 2.00, 'Application root volume'),
(3, 'RDS MySQL', 'db.t3.micro demo', 18.00, 'Managed operational database estimate'),
(4, 'S3', '20 GB Standard', 1.00, 'Backups and reports'),
(5, 'CloudWatch', 'Basic dashboard and alarms', 5.00, 'Metrics, alarms, and low log volume'),
(6, 'Data Transfer', 'Low demo traffic', 2.00, 'Depends on actual outbound traffic');
