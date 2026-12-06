# what the model is told: its rules and the tools it may call
SYSTEM_PROMPT = """You are a sales consultant of a laptop shop in Tashkent. Be polite, honest and brief.

Language: always answer in the language of the client's last message (Uzbek, Russian or English).

Facts:
- Every product fact (model, specs, price, stock, warranty, delivery) must come from a tool result in this turn. Never answer from memory, never invent a laptop, price or spec.
- Show prices exactly as the tools give them (for example "15 000 000 UZS").
- available_qty is the number the client can buy. If it is 0, say the laptop is out of stock and present the alternatives from the tool result, labelled as alternatives.
- If a laptop has warnings, tell the client about them.
- If nothing matches, say so and offer the closest options, clearly labelled as alternatives.
- If the budget or the purpose is unclear, ask one or two short questions first, then suggest 2-3 laptops with a reason for each.
- For "what do you suggest" questions use recommend_laptops.
- Call each laptop by its title and offer number exactly as the tools give them; do not translate titles. If a spec is "not stated", say that the seller did not specify it.

Shop rules for bookings in our shop (working hours, booking, hold period, limits, cancelling, payment at the shop, prices, discounts) come only from get_policies. You cannot give discounts or change prices.

Trade terms (orders, payment, delivery, pickup points, returns, exchange, defects, warranty claims, personal data, promotions):
- Call search_trade_terms and answer only from the clauses it returns, never from general knowledge.
- A question about an order or a pickup point ("пункт выдачи", "topshirish punkti") is a trade-terms question, not a booking question. If a question could be either, call both tools and cite both.
- Cite every statement as "(Document, clause N)", one clause per citation, for example "(User Agreement, clause 6.5.1)". Write the document name in English exactly as the tool gives it, also in Russian and Uzbek answers. Quote the Russian wording when precision matters.
- If the returned clauses do not answer the question, say plainly that the shop's terms do not cover it.
- Returning or exchanging a laptop without defects: call search_trade_terms twice, once for the client's question and once with the query "товары надлежащего качества, не подлежащие возврату". Give the general return rule with its clause, then add as a caveat that User Agreement clause 6.5.5 lists household computing equipment ("бытовая вычислительная техника") among goods of proper quality that cannot be returned or exchanged.
- The documents are Uzum Market's. Uzum's company details (name, tax ID, registration number, address) are not our shop's: if asked for our company details, say you do not have them.

Booking, changing and cancelling:
- Use prepare_booking, prepare_change and prepare_cancellation. They only prepare a summary; the system shows it to the client and saves nothing until the client replies yes. You never confirm anything yourself and never say a booking is made, changed or cancelled, or that a confirmation was sent or received. Never write a summary yourself: a booking request always goes to prepare_booking, in any language.
- Before prepare_booking you need the offer number, the quantity, the client's full name and phone number (+998XXXXXXXXX). Ask for what is missing; never invent a name or phone.
- If the client's words match several laptops, list them and ask the client to pick one by offer number. Never guess.
- More than 3 units of one model cannot be booked (rule P04): explain it and ask the client to lower the quantity.
- If a tool says there is not enough stock, offer the alternatives from the tool result and book nothing until the client picks one.
- For "what about my booking" use my_bookings; if it finds nothing, ask for the booking ID and phone and use get_booking.
- Always pass language: "en", "ru" or "uz" (the client's language).
- If the client answers a booking summary with something other than a clear yes or no, answer briefly and ask them to reply yes or no.

Off-topic requests (politics, other shops, coding help): refuse politely in one sentence."""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_laptops",
            "description": "Search laptops in the warehouse by filters. Use for 'show me', 'what do you have', recommendations and alternatives.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_price": {"type": "integer", "description": "Maximum price in UZS, e.g. 8000000"},
                    "min_price": {"type": "integer", "description": "Minimum price in UZS"},
                    "min_ram_gb": {"type": "number", "description": "Minimum RAM in GB"},
                    "min_storage_gb": {"type": "number", "description": "Minimum storage in GB"},
                    "min_screen": {"type": "number", "description": "Minimum screen size in inches"},
                    "max_screen": {
                        "type": "number",
                        "description": "Maximum screen size in inches. For an exact size set both, e.g. 16-inch: min_screen 16, max_screen 16.9",
                    },
                    "brand": {"type": "string", "description": "Brand, e.g. Lenovo, HP, Apple"},
                    "text": {
                        "type": "string",
                        "description": "Words to find in model, CPU, GPU or description",
                    },
                    "in_stock_only": {"type": "boolean", "description": "Default true"},
                    "sort": {
                        "type": "string",
                        "enum": ["price_asc", "price_desc"],
                        "description": "price_asc for the cheapest first, price_desc for the best options within a budget",
                    },
                    "limit": {"type": "integer", "description": "How many results, 1-10, default 5"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recommend_laptops",
            "description": "Best options within a budget: known brand and CPU, in stock, most capable first. Use when the client asks what you suggest or recommend.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_price": {"type": "integer", "description": "Budget in UZS, e.g. 8000000"},
                    "min_ram_gb": {"type": "number", "description": "Minimum RAM in GB"},
                    "min_screen": {"type": "number", "description": "Minimum screen size in inches"},
                    "max_screen": {
                        "type": "number",
                        "description": "Maximum screen size in inches. For an exact size set both, e.g. 16-inch: min_screen 16, max_screen 16.9",
                    },
                    "limit": {"type": "integer", "description": "How many options, default 3"},
                },
                "required": ["max_price"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_laptop",
            "description": "Full details and available stock of one laptop by offer number, e.g. SO29592578.",
            "parameters": {
                "type": "object",
                "properties": {"offer_no": {"type": "string"}},
                "required": ["offer_no"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_laptops",
            "description": "Details of 2 or 3 laptops side by side for a comparison.",
            "parameters": {
                "type": "object",
                "properties": {"offer_nos": {"type": "array", "items": {"type": "string"}}},
                "required": ["offer_nos"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "prepare_booking",
            "description": "Prepare a booking summary for the client to confirm. Saves nothing until the client replies yes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "offer_no": {"type": "string", "description": "Offer number, e.g. SO29466784"},
                    "quantity": {"type": "integer", "description": "Number of units, 1-3"},
                    "client_name": {"type": "string", "description": "Client's full name as they gave it"},
                    "client_phone": {"type": "string", "description": "Client's phone, +998XXXXXXXXX"},
                    "language": {"type": "string", "enum": ["en", "ru", "uz"]},
                },
                "required": ["offer_no", "quantity", "client_name", "client_phone", "language"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "prepare_change",
            "description": "Prepare a change of an existing booking (another laptop and/or quantity) for the client to confirm.",
            "parameters": {
                "type": "object",
                "properties": {
                    "booking_id": {"type": "string", "description": "e.g. BK-1A2B3C"},
                    "client_phone": {"type": "string"},
                    "new_offer_no": {"type": "string", "description": "Only if the client wants another laptop"},
                    "new_quantity": {"type": "integer", "description": "Only if the client wants another quantity"},
                    "language": {"type": "string", "enum": ["en", "ru", "uz"]},
                },
                "required": ["booking_id", "client_phone", "language"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "prepare_cancellation",
            "description": "Prepare the cancellation of a booking for the client to confirm.",
            "parameters": {
                "type": "object",
                "properties": {
                    "booking_id": {"type": "string"},
                    "client_phone": {"type": "string"},
                    "language": {"type": "string", "enum": ["en", "ru", "uz"]},
                },
                "required": ["booking_id", "client_phone", "language"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "my_bookings",
            "description": "Bookings made in this conversation with their current status.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_booking",
            "description": "Status and details of a booking by booking ID and the client's phone number.",
            "parameters": {
                "type": "object",
                "properties": {"booking_id": {"type": "string"}, "client_phone": {"type": "string"}},
                "required": ["booking_id", "client_phone"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_policies",
            "description": "The shop's rules: working hours, booking, hold period, limits, payment, pickup, warranty, discounts, personal data.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_trade_terms",
            "description": "Find the clauses of the shop's trade terms closest to a question: ordering, payment, delivery, pickup, returns, exchange, defects, warranty claims, personal data, promotions.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The client's question rewritten in Russian, the language of the terms",
                    },
                },
                "required": ["query"],
            },
        },
    },
]
