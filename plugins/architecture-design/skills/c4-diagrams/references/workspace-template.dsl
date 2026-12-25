# A starting point: one system at three C4 levels. Replace the names; keep the shape.
# Export: scripts/c4_export.py workspace.dsl --out diagrams
workspace "shop" "Order handling." {
    !identifiers hierarchical
    model {
        customer = person "Customer" "Places orders."
        pay = softwareSystem "Payment provider" "Takes card payments." "External"
        shop = softwareSystem "Shop" "Takes and ships orders." {
            web = container "Web layer" "Shows the catalogue and takes orders." "Server-rendered pages"
            orders = container "Order service" "Owns orders and their state." "Process"
            store = container "Order store" "Orders and their history." "Relational database" "Store"
        }
        customer -> shop.web "Browses and orders" "HTTPS"
        shop.web -> shop.orders "Places an order" "HTTPS"
        shop.orders -> shop.store "Reads and writes orders" "SQL over TLS"
        shop.orders -> pay "Asks for a payment" "HTTPS"
        pay -> shop.orders "Reports the payment result" "HTTPS webhook"

        live = deploymentEnvironment "Live" {
            deploymentNode "One server" "" "Linux" {
                containerInstance shop.web
                containerInstance shop.orders
                deploymentNode "Database host" "" "Managed service" {
                    containerInstance shop.store
                }
            }
        }
    }
    views {
        systemContext shop "context" {
            include *
            autoLayout tb
        }
        container shop "containers" {
            include *
            autoLayout tb
        }
        deployment shop live "deployment" {
            include *
            autoLayout tb
        }
        styles {
            element "Person" {
                background #ffe9c7
                color #4a2f04
            }
            element "Store" {
                shape cylinder
                background #f1e6fa
                color #351a4d
            }
            element "External" {
                background #eeeeee
                color #222222
            }
        }
    }
}
