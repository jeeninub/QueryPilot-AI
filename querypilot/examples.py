"""Worked examples. The ones closest to a question are added to the prompt.

They hold no answers, because an answer is only right for one state of the data.
tests/test_examples.py runs every query here and checks that none of them repeats
a benchmark question.
"""

_REVENUE_AFTER_DISCOUNT = """SELECT SUM(t.price * t.stock_quantity * (100 - COALESCE(d.pct_discount, 0)) / 100.0) AS revenue
FROM t_shirts t
LEFT JOIN discounts d ON d.t_shirt_id = t.t_shirt_id
WHERE {where}"""

EXAMPLES = [
    {
        "question": "How many t-shirts do we have left for Nike in XS size and white color?",
        "sql": "SELECT SUM(stock_quantity) AS units FROM t_shirts "
        "WHERE brand = 'Nike' AND color = 'White' AND size = 'XS'",
    },
    {
        "question": "How much is the total price of the inventory for all S-size t-shirts?",
        "sql": "SELECT SUM(price * stock_quantity) AS inventory_value FROM t_shirts WHERE size = 'S'",
    },
    {
        "question": "If we sell all the Levi's t-shirts today with discounts applied, how much revenue will we generate?",
        "sql": _REVENUE_AFTER_DISCOUNT.format(where="t.brand = 'Levi'"),
    },
    {
        "question": "If we sell all the Levi's t-shirts today, how much revenue will we generate without discount?",
        "sql": "SELECT SUM(price * stock_quantity) AS revenue FROM t_shirts WHERE brand = 'Levi'",
    },
    {
        "question": "How much will we make from all large Nike t-shirts after discounts?",
        "sql": _REVENUE_AFTER_DISCOUNT.format(where="t.brand = 'Nike' AND t.size = 'L'"),
    },
    {
        "question": "Which color has the lowest stock?",
        "sql": "SELECT color, SUM(stock_quantity) AS units FROM t_shirts "
        "GROUP BY color ORDER BY units ASC LIMIT 1",
    },
    {
        "question": "Which Adidas t-shirts are not on sale?",
        "sql": "SELECT t.t_shirt_id, t.color, t.size FROM t_shirts t "
        "LEFT JOIN discounts d ON d.t_shirt_id = t.t_shirt_id "
        "WHERE t.brand = 'Adidas' AND d.t_shirt_id IS NULL",
    },
]
