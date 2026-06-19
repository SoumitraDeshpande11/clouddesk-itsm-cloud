CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(150) UNIQUE NOT NULL,
    password_hash VARCHAR(255),
    role ENUM('ADMIN','MANAGER','STAFF','EXECUTIVE') NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sessions (
    token VARCHAR(128) PRIMARY KEY,
    user_id INT NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS tickets (
    id INT AUTO_INCREMENT PRIMARY KEY,
    title VARCHAR(200) NOT NULL,
    description TEXT,
    priority ENUM('LOW','MEDIUM','HIGH','CRITICAL') NOT NULL DEFAULT 'MEDIUM',
    status ENUM('OPEN','IN_PROGRESS','PENDING_APPROVAL','RESOLVED','CLOSED') NOT NULL DEFAULT 'OPEN',
    assigned_to INT NULL,
    created_by INT NOT NULL,
    department VARCHAR(100) NOT NULL DEFAULT 'Infrastructure',
    category VARCHAR(100) NOT NULL DEFAULT 'Incident',
    sla_met BOOLEAN NOT NULL DEFAULT TRUE,
    resolution_hours DECIMAL(8,2) NULL,
    reopened_count INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (assigned_to) REFERENCES users(id),
    FOREIGN KEY (created_by) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS workflow_approvals (
    id INT AUTO_INCREMENT PRIMARY KEY,
    ticket_id INT NOT NULL,
    approver_id INT NOT NULL,
    approval_status ENUM('PENDING','APPROVED','REJECTED') NOT NULL DEFAULT 'PENDING',
    comments TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (ticket_id) REFERENCES tickets(id),
    FOREIGN KEY (approver_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NULL,
    action VARCHAR(200) NOT NULL,
    entity_type VARCHAR(100) NOT NULL,
    entity_id INT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS infrastructure_metrics (
    id INT AUTO_INCREMENT PRIMARY KEY,
    captured_at TIMESTAMP NOT NULL,
    cpu_percent DECIMAL(5,2) NOT NULL,
    memory_percent DECIMAL(5,2) NOT NULL,
    storage_percent DECIMAL(5,2) NOT NULL,
    availability_percent DECIMAL(5,2) NOT NULL
);

CREATE TABLE IF NOT EXISTS cost_estimates (
    id INT AUTO_INCREMENT PRIMARY KEY,
    service VARCHAR(100) NOT NULL,
    tier VARCHAR(100) NOT NULL,
    monthly_cost_usd DECIMAL(10,2) NOT NULL,
    notes TEXT
);

INSERT INTO users (id, name, email, role) VALUES
(1, 'Aarav Admin', 'admin@clouddesk.local', 'ADMIN'),
(2, 'Meera Manager', 'manager@clouddesk.local', 'MANAGER'),
(3, 'Rohan Staff', 'staff@clouddesk.local', 'STAFF'),
(4, 'Executive User', 'executive@clouddesk.local', 'EXECUTIVE')
ON DUPLICATE KEY UPDATE email = VALUES(email);

INSERT INTO tickets
(id, title, description, priority, status, assigned_to, created_by, department, category, sla_met, resolution_hours, reopened_count)
VALUES
(1, 'VPN access issue', 'Remote users cannot connect to VPN.', 'HIGH', 'OPEN', 3, 2, 'Network Operations', 'Incident', TRUE, NULL, 1),
(2, 'Laptop replacement approval', 'Damaged laptop requires approval.', 'MEDIUM', 'PENDING_APPROVAL', 3, 2, 'End User Computing', 'Service Request', TRUE, NULL, 0),
(3, 'Email delivery delay', 'Multiple users reporting email delivery delay.', 'CRITICAL', 'IN_PROGRESS', 3, 1, 'Messaging', 'Major Incident', FALSE, NULL, 2),
(4, 'Database backup validation', 'Verify backup and restore readiness.', 'HIGH', 'RESOLVED', 3, 1, 'Cloud Platform', 'Maintenance', TRUE, 3.00, 0),
(5, 'SLA dashboard request', 'Executive team needs weekly SLA and incident trend dashboard.', 'LOW', 'OPEN', 3, 4, 'Analytics', 'Reporting', TRUE, NULL, 0)
ON DUPLICATE KEY UPDATE title = VALUES(title);

INSERT INTO workflow_approvals
(id, ticket_id, approver_id, approval_status, comments)
VALUES
(1, 2, 2, 'PENDING', 'Waiting for manager approval and asset stock confirmation.'),
(2, 4, 1, 'APPROVED', 'Backup restore test accepted for weekly compliance report.'),
(3, 5, 2, 'PENDING', 'Analytics dashboard scope under review.')
ON DUPLICATE KEY UPDATE comments = VALUES(comments);

INSERT INTO cost_estimates
(id, service, tier, monthly_cost_usd, notes)
VALUES
(1, 'EC2 Linux', 'Demo t3.micro', 8.00, 'Single app server estimate before free-tier adjustments'),
(2, 'EBS gp3', '20 GB', 2.00, 'Application root volume'),
(3, 'RDS MySQL', 'db.t3.micro demo', 18.00, 'Managed operational database estimate'),
(4, 'S3', '20 GB Standard', 1.00, 'Backups and reports'),
(5, 'CloudWatch', 'Basic dashboard and alarms', 5.00, 'Metrics, alarms, and low log volume'),
(6, 'Data Transfer', 'Low demo traffic', 2.00, 'Depends on actual outbound traffic')
ON DUPLICATE KEY UPDATE monthly_cost_usd = VALUES(monthly_cost_usd);
