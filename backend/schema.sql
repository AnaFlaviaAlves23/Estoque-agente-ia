CREATE TABLE IF NOT EXISTS products (
  code        VARCHAR(20)   NOT NULL PRIMARY KEY,
  description VARCHAR(200)  NOT NULL,
  unit_price  DECIMAL(10,2) NOT NULL,
  stock       INT           NOT NULL,
  CONSTRAINT chk_price CHECK (unit_price >= 0),
  CONSTRAINT chk_stock CHECK (stock >= 0)
);

CREATE TABLE IF NOT EXISTS orders (
  id           VARCHAR(20) NOT NULL PRIMARY KEY,
  customer     VARCHAR(100) NULL,
  status       ENUM('RASCUNHO','CONFIRMADO','CANCELADO') NOT NULL DEFAULT 'RASCUNHO',
  total        DECIMAL(12,2) NULL,          -- só preenchido ao confirmar
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  confirmed_at DATETIME NULL,
  cancelled_at DATETIME NULL
);

CREATE TABLE IF NOT EXISTS order_items (
  id           INT AUTO_INCREMENT PRIMARY KEY,
  order_id     VARCHAR(20) NOT NULL,
  product_code VARCHAR(20) NOT NULL,
  quantity     INT NOT NULL,
  unit_price   DECIMAL(10,2) NULL,          -- congelado na confirmação
  CONSTRAINT chk_qty CHECK (quantity > 0),
  FOREIGN KEY (order_id) REFERENCES orders(id),
  FOREIGN KEY (product_code) REFERENCES products(code)
);