"""Plain-language help shown at the top of every back-office page.

Each entry has an ``intro`` (one or two sentences, always visible) and ``items``:
(title, explanation) pairs for each section, tool or option on the page.
Keys are back-office URL names, or "app_label.model_name" for the record
screens (products, coupons, settings and so on). Edit the wording here; no
template changes are needed.
"""

HELP = {
    # ------------------------------------------------------------------ orders
    "dashboard": {
        "intro": "Today's business at a glance. Every number links to the work behind it, so start your day here.",
        "items": [
            ("Daily / This month", "Switches every figure on the page between today and the current calendar month."),
            ("Orders and revenue", "Paid orders and their value for the period. Unpaid (Placed) orders are not counted."),
            ("Awaiting confirmation", "Paid orders nobody has confirmed yet. Confirming starts the delivery clock, so clear these first."),
            ("Pending dispatch", "Orders that are confirmed or packed but have not left the store."),
            ("Flagged for review", "Orders that need a person to look at them, for example because their PIN code was switched off "
                                   "or the address did not match the PIN code."),
            ("Revenue chart", "Paid revenue per day (or per day this month). The number in brackets is the order count."),
            ("Top-selling products", "Best sellers by quantity for the period."),
            ("Low stock and Near expiry", "Pack sizes at or below the low-stock level, and batches that expire soon. "
                                          "Both levels are set in Settings, under Orders and stock."),
            ("By city and By PIN code", "Where the period's orders came from."),
        ],
    },
    "orders": {
        "intro": "Every paid order, most urgent first. Use the filters to find an order, then open it to confirm, pack, assign or refund it.",
        "items": [
            ("Priority", "Red Urgent, amber High, green Normal. Worked out from the due date, perishable items and express "
                         "delivery, and recalculated whenever the order changes. Orders not yet confirmed show a dash."),
            ("Due", "The date the customer was promised. It counts working days only and skips holidays."),
            ("Status filter", "Unpaid (Placed) orders are hidden unless you pick Placed here. They expire on their own if the "
                              "customer never pays."),
            ("Flagged only", "Shows only orders waiting for a review, such as an address that did not match its PIN code."),
            ("Staff", "Filters by the delivery person the order is assigned to."),
            ("Export CSV", "Downloads the orders you are looking at now, with the same filters."),
            ("Live updates", "The list refreshes by itself when delivery staff update an order."),
        ],
    },
    "order": {
        "intro": "One order from start to finish. Move it along with Update, and check the history to see who did what.",
        "items": [
            ("Status badges", "Order status, payment status, priority, due date, and Perishable when any item spoils quickly."),
            ("Change status to", "Lists only the steps allowed from where the order is now: Paid, Confirmed, Packed, "
                                 "Assigned, Dispatched, then Delivered or Failed. The customer gets an email at the key steps."),
            ("Refund through the payment gateway", "When you cancel a paid order, ticking this sends the money back automatically. "
                                                   "Untick it only if you will refund by hand."),
            ("Change assignment", "Gives the order to a delivery person, or to a courier with a tracking number."),
            ("Refund", "Refunds part or all of the payment, for example for a damaged item."),
            ("Customer requests", "Cancellation or return requests from the customer. Approve moves the order for you; "
                                  "Reject keeps it as it is."),
            ("Map position", "Where the order will be delivered. Position says where it came from: the customer's own map pin "
                             "(most accurate), a lookup of the typed address, or staff. Drag the pin or type coordinates "
                             "if it is wrong. Geocode again looks the typed address up afresh."),
            ("Packing slip and Invoice", "Printable slip for the packer, and the GST invoice for the customer."),
            ("History", "Every change, with time and who made it. Card and bank details are never stored."),
        ],
    },
    "map": {
        "intro": "All open orders on a map, coloured by priority. Use it to see where orders are and to build delivery routes.",
        "items": [
            ("Filters", "Narrow the pins by status, order date, priority, city or delivery person, then press Apply."),
            ("Numbered circles", "Nearby orders grouped together. Zoom in or click a circle to split it."),
            ("Order panel", "Click a pin to see the order. You can change its status or add it to a route from there."),
            ("By PIN code", "Builds a route from every routable order in one PIN code."),
            ("Draw an area on the map", "Click points around a neighbourhood, then Finish area. Every order inside goes on the route."),
            ("Selected orders", "Builds a route from the orders you added one by one with Add to route."),
            ("Route name, date and staff", "Name the run, choose its day, and optionally assign it now. You can assign it later "
                                           "on the route page."),
            ("One route per order", "An order already on an open route is left out of new routes, so it is never planned twice."),
        ],
    },
    "routes": {
        "intro": "Delivery runs you have built. Open one to reorder stops, assign it, or print the route sheet.",
        "items": [
            ("Status", "Draft while you plan, Ready once assigned, In progress once the first stop is dispatched, "
                       "and Done when every stop has an outcome."),
            ("Distance", "Straight-line distance from the central store through every stop. Real road distance will be a little longer."),
            ("Build a route on the map", "Routes are created from the Order map page."),
        ],
    },
    "route": {
        "intro": "One delivery run. Check the order of stops, assign it to a driver, and give them the PDF or navigation links.",
        "items": [
            ("Stops in visit order", "Drag a row by its handle, or use the arrows, to change the order. It saves straight away "
                                     "and the distance and times are recalculated."),
            ("Re-sequence automatically", "Puts the stops back in the shortest order, starting from the central store."),
            ("Remove (×)", "Takes an order off this route so it can go on another one."),
            ("Navigation", "Opens the stops in Google Maps. Long routes are split into legs because map links allow only a few stops each."),
            ("Assign route", "Gives the route and its orders to the chosen delivery person. Packed orders move to Assigned "
                             "and appear on that person's My deliveries page."),
            ("Download PDF / Print route map", "A route sheet with stops, phone numbers and items for the driver."),
            ("Delete route", "Removes the route only. The orders stay as they are and can be routed again."),
        ],
    },
    "delivery": {
        "intro": "Your deliveries for today. Update each order as soon as you finish it so the office and customer see it straight away.",
        "items": [
            ("Delivered", "Marks the order delivered. The customer gets a confirmation email."),
            ("Failed", "Use when the delivery could not happen. Type the reason first, such as customer not available."),
            ("Reschedule", "Use when the customer asks for another day. The office plans it on a new route."),
            ("Directions", "Opens Google Maps with directions to this address."),
            ("Route buttons", "Open your route with every stop in order, navigation links and the printable sheet."),
        ],
    },
    # --------------------------------------------------------------- catalogue
    "pins": {
        "intro": "Every PIN code you deliver to, or plan to. A customer can only order when their PIN code is Active.",
        "items": [
            ("Status", "Active takes orders. Coming soon shows the area and collects notify sign-ups but takes no orders. "
                       "Inactive blocks orders and flags open ones for review."),
            ("Charge and Free over", "Delivery charge for this PIN code, and the order value above which delivery is free."),
            ("Days and Cut-off", "Delivery time in working days, and the time after which an order counts from the next working day."),
            ("Delivery by", "Own staff, or a courier partner."),
            ("Slots", "Whether customers pick a delivery time window at checkout."),
            ("Open orders and Sign-ups", "Orders still being delivered, and people waiting to hear when this area opens."),
            ("Bulk upload CSV", "Add or update many PIN codes at once from a spreadsheet."),
            ("Copy settings", "Set up one PIN code, then copy its settings to others. Explained in the panel at the bottom."),
        ],
    },
    "pin_edit": {
        "intro": "Delivery settings for one PIN code. Changes apply straight away to the storefront, checkout and the order map.",
        "items": [
            ("Code, City and Area name", "What customers see when they check their PIN code."),
            ("Group", "Puts several PIN codes together, such as Hyderabad West, so you can switch products on or off for all of them at once."),
            ("Status", "Active takes orders. Coming soon collects sign-ups only. Inactive blocks new orders and flags open ones for review."),
            ("Delivery charge and Free delivery threshold", "What delivery costs here, and the order value above which it is free. "
                                                            "Leave the threshold blank to always charge."),
            ("Estimated delivery days", "Working days to deliver. Leave blank to use the store-wide promise in Settings."),
            ("Same-day cut-off", "Orders after this time count from the next working day. Blank uses the store-wide cut-off."),
            ("Delivery method", "Own staff, or a courier partner (you add a tracking number when assigning)."),
            ("Offers slots and Delivery slots", "Turn on to let customers choose a time window at checkout. "
                                                "Add the windows in the table below."),
            ("Map centre (latitude and longitude)", "The middle of the PIN code area. Used to place orders on the map and to "
                                                    "spot addresses that are too far away."),
        ],
    },
    "pin_new": None,  # same as pin_edit
    "pin_upload": {
        "intro": "Add or update many PIN codes at once. Download your spreadsheet as CSV and upload it here.",
        "items": [
            ("Existing PIN codes", "Updated with the columns you include. Columns you leave out are not changed."),
            ("New PIN codes", "Created. Code, city and area name are needed."),
            ("Errors", "Rows with a problem are skipped and listed after the upload, so you can fix them and upload again."),
        ],
    },
    "notify": {
        "intro": "People waiting for their area to open, and PIN codes visitors searched for. Use it to decide where to deliver next.",
        "items": [
            ("Subscribed", "People who asked to be told when this PIN code starts delivering."),
            ("Already emailed", "Subscribers who have had the launch email. Nobody is emailed twice."),
            ("Searches", "How often visitors entered this PIN code while it was not Active."),
            ("Preview email", "See the launch email, then send it to everyone not yet emailed. The PIN code must be Active."),
            ("Automatic sending", "Turn on Notify auto send in Settings to email subscribers as soon as a PIN code becomes Active."),
        ],
    },
    "notify_preview": {
        "intro": "The launch email exactly as subscribers will get it. Send it once the PIN code is Active.",
        "items": [
            ("Send", "Emails every subscriber who has not been emailed yet and has not unsubscribed. Each email has an unsubscribe link."),
        ],
    },
    "matrix": {
        "intro": "Which products can be delivered where. Use it to stop selling a product in one area without hiding it everywhere.",
        "items": [
            ("Default column", "Everywhere means the product sells in every Active PIN code unless a cell says Off. "
                               "Only where on means it sells only where a cell says On. Click it to switch."),
            ("(on) / (off) in brackets", "No rule here. The cell follows the product's default, shown in brackets."),
            ("On / Off", "A rule set here. Click a cell to go Default, then On, then Off, then back to Default."),
            ("By PIN group / By PIN code", "Set rules for a whole group at once, or for one PIN code. A PIN code rule beats a group rule."),
            ("Pack sizes and PIN prices", "To switch off one pack size, or charge a different price in one PIN code, open the product page."),
            ("Stock", "A product with no sellable stock cannot be delivered anywhere, whatever this grid says."),
        ],
    },
    "inventory": {
        "intro": "Stock in the central store, tracked per pack size and batch. Sales take stock from the batch that expires first.",
        "items": [
            ("Receive stock", "Record a delivery from a supplier as a new batch, with its best-before date. "
                              "Unit cost is used for the inventory value report."),
            ("Adjust stock", "Correct a batch: a negative number removes stock (wastage, damage), a positive one adds it. "
                             "Every adjustment needs a reason and is kept in Recent movements."),
            ("Low stock", "Pack sizes at or below the low-stock level set in Settings."),
            ("Near expiry", "Batches that expire within the number of days set in Settings. Expired batches are never sold."),
            ("Sellable", "Stock that can be sold now. When it reaches zero the product shows as out of stock everywhere."),
            ("Recent movements", "Every change to stock: sales, cancellations put back, receipts and adjustments, with who made them."),
        ],
    },
    # ---------------------------------------------------------------- business
    "customers": {
        "intro": "Customers with an account. Guest checkouts are not listed here; find them on the Orders page by name or phone.",
        "items": [
            ("Search", "By name, email or phone."),
            ("Open support requests", "Cancellation and return requests waiting for an answer. Open the order to approve or reject."),
            ("Privacy", "Opening a customer record is written to the audit log."),
        ],
    },
    "customer": {
        "intro": "One customer's profile, addresses and orders. Opening this page is written to the audit log.",
        "items": [
            ("PIN history", "PIN codes the customer has used, so you can see if they moved."),
            ("Support requests", "Their cancellation and return requests and how each was answered."),
        ],
    },
    "reports": {
        "intro": "Sales, delivery, tax and stock figures for the dates you choose. Most tables can be downloaded as CSV for your accountant.",
        "items": [
            ("From and To", "The period for every figure on the page. Only paid orders count."),
            ("Delivery success", "Delivered orders as a share of delivered plus failed. A dash means nothing was delivered yet."),
            ("Repeat customers", "Share of paying customers who ordered more than once."),
            ("Sales tables", "By product, category, PIN code, and area and city."),
            ("GST summary", "Taxable value and tax by rate. CGST and SGST for orders in the store's state, IGST for others."),
            ("Inventory valuation", "Value of stock on hand today, at the batch cost price where you recorded one."),
            ("Demand by PIN code", "Sign-ups, searches and orders per PIN code. Lots of demand with no service means it is worth opening."),
        ],
    },
    # ------------------------------------------------------- record screens
    "catalog.product": {
        "intro": "Products customers can buy. Each product has one or more pack sizes (variants), each with its own price and stock.",
        "items": [
            ("Name, descriptions and ingredients", "Shown on the product page. Allergens and shelf life are shown as their own lines."),
            ("Spice level and dietary tags", "Used by the storefront filters, such as Vegan or Mild."),
            ("Other names and spellings", "Extra words customers may search for: other spellings (putharekulu), English or Telugu "
                                          "names (paper sweet, bellam). Search already forgives small typos; add words here for "
                                          "names that look different."),
            ("Perishable", "Perishable products get higher delivery priority. Unknown follows the category's setting."),
            ("Available everywhere", "On: sells in every Active PIN code unless switched off on the Availability page. "
                                     "Off: sells only where switched on."),
            ("Visible", "Untick to hide the product from the store for now, for example while you prepare it."),
            ("Featured", "Shows the product in the home page's featured row."),
            ("Deleted", "Hides the product for good but keeps it for old orders and reports. Use this instead of the Delete button."),
            ("Related products", "Suggested on the product page as You may also like."),
            ("Variants", "Pack sizes. Price is what the customer pays; MRP, if higher, is shown crossed out. "
                         "Weight is used for delivery and the packing slip."),
            ("Product images", "The first image is the main one. Mark lifestyle photos so they show after the pack shots. "
                               "Alt text describes the photo for screen readers."),
            ("Product availability", "Switch a pack size on or off, or set a different price, for one PIN code or PIN group."),
        ],
    },
    "catalog.category": {
        "intro": "Shelves in the store, such as Pickles or Snacks. Customers browse and filter by them.",
        "items": [("Perishable", "Products in a perishable category get higher delivery priority unless the product says otherwise.")],
    },
    "catalog.variant": {
        "intro": "Pack sizes of every product, with SKU, price and weight. Usually easier to edit from the product page.",
        "items": [],
    },
    "catalog.productavailability": {
        "intro": "Individual on/off and price rules per PIN code or PIN group. The Availability page shows the same rules as a grid.",
        "items": [("Price override", "Charges this price instead of the normal one in that PIN code or group.")],
    },
    "catalog.stockbatch": {
        "intro": "Every stock batch. Use the Inventory page to receive or adjust stock, so each change is recorded as a movement.",
        "items": [],
    },
    "catalog.stockmovement": {
        "intro": "The stock ledger: every sale, return, receipt and adjustment. It is read-only so the history cannot be changed.",
        "items": [],
    },
    "catalog.review": {
        "intro": "Customer reviews. Signed-in customers can review; buyers' reviews are marked Verified purchase. "
                 "Untick Approved to hide a review.",
        "items": [],
    },
    "catalog.dietarytag": {
        "intro": "Labels such as Vegan or Gluten free. Add them to products, and customers can filter by them.",
        "items": [],
    },
    "content.banner": {
        "intro": "Banners on the home page carousel. Use them for festivals, offers and new arrivals.",
        "items": [
            ("Title, subtitle and campaign", "The words on the banner. Campaign is a label for your own records, such as Sankranti 2027."),
            ("Image and link", "The picture shown, and where the button goes, such as a category or product page."),
            ("Starts and ends", "The banner shows only between these times, so you can set up a festival banner in advance. "
                                "Leave blank for no limit."),
            ("Active and sort order", "Untick Active to hide it at once. Lower sort numbers show first."),
        ],
    },
    "content.post": {
        "intro": "Recipes and blog posts. They bring visitors in from search and can link to the products used.",
        "items": [
            ("Kind", "Recipe or blog post."),
            ("Published", "The date it went live. Leave blank to keep it as a draft that customers cannot see."),
            ("Products", "Listed under the post as Shop the ingredients, with links to each product."),
        ],
    },
    "orders.coupon": {
        "intro": "Discount codes customers type at checkout. Each coupon is checked again when the order is paid.",
        "items": [
            ("Kind", "Percentage off, a flat rupee amount off, or buy X get Y free."),
            ("Value and Max discount", "The percent or rupee amount. Max discount caps a percent coupon, for example 10% up to ₹100."),
            ("Buy quantity and Get quantity", "Only for buy X get Y. Buy 2 get 1 means that for every three of the same pack "
                                              "in the cart, one is free."),
            ("Products and Categories", "Leave both empty for the whole store, or limit the coupon to these items."),
            ("Min order value", "The cart must reach this amount before the coupon works."),
            ("Valid from and until", "The coupon only works between these times."),
            ("Usage limit and Per customer limit", "How many times it can be used in total and by one customer. Blank means no limit."),
            ("Active", "Untick to stop the coupon at once without deleting it."),
        ],
    },
    "orders.order": {
        "intro": "Raw order records. Use the Orders page for day-to-day work; it handles status changes, emails and refunds properly.",
        "items": [],
    },
    "orders.customerrequest": {
        "intro": "Customer cancellation and return requests. Answer them from the order page so the order moves along with the answer.",
        "items": [],
    },
    "orders.refund": {"intro": "Every refund made, with the gateway reference. Read-only.", "items": []},
    "orders.webhookevent": {"intro": "Messages received from the payment gateway, kept for checking payments. Read-only.", "items": []},
    "core.sitesettings": {
        "intro": "Store-wide settings. Every change takes effect within a minute on the storefront and back office, and is written to the audit log.",
        "items": [
            ("Store", "Name, support email and phone shown in the footer, emails and invoices."),
            ("Compliance", "Legal name, FSSAI licence and GSTIN printed on invoices. Store state decides CGST and SGST versus IGST."),
            ("Central store", "Address and map position where every route starts."),
            ("Delivery clock", "The default delivery promise, same-day cut-off and working days. A PIN code can override the "
                               "promise and cut-off. Express delivery is an optional faster, paid option at checkout."),
            ("Orders and stock", "How long an unpaid order waits before it expires, how long customers can cancel or return, "
                                 "and the low-stock and near-expiry levels."),
            ("Brand", "Logo and colours for the storefront and back office. Text colours must stay readable, so low-contrast "
                      "choices are refused."),
            ("Notify list", "Email waiting subscribers automatically when a PIN code becomes Active, or only after you preview it."),
            ("Maps and routes", "Map background, how addresses are located, and the speed and stop time used to estimate route times."),
        ],
    },
    "core.holiday": {
        "intro": "Days you do not deliver. Delivery dates and priorities skip them, like weekends.",
        "items": [],
    },
    "core.stocklocation": {"intro": "Places stock is kept. The central store is where routes start.", "items": []},
    "core.auditlog": {
        "intro": "A permanent record of important actions: settings, prices, stock, order status, refunds and customer data views. Read-only.",
        "items": [("Actor", "The staff member, or the system process (for example the payment gateway) that made the change.")],
    },
    "accounts.user": {
        "intro": "Staff and customer accounts. Give staff a role to decide which pages they can open.",
        "items": [
            ("Staff status", "Lets the person sign in to the back office."),
            ("Groups (roles)", "Super Admin, Product Manager, Order Manager, Delivery Staff, Support Staff, or Accountant or Viewer. "
                               "Each role opens only the pages that job needs."),
            ("Superuser", "Full access including Settings and roles. Keep this to the owner."),
        ],
    },
    "auth.group": {
        "intro": "Roles and what each can do. The built-in roles are kept up to date automatically; change them with care.",
        "items": [],
    },
    "accounts.favourite": {"intro": "Products customers saved to their favourites.", "items": []},
    "locations.pincode": {
        "intro": "Raw PIN code records. The PIN codes page is easier and explains every setting.",
        "items": [],
    },
    "locations.pingroup": {
        "intro": "Groups of PIN codes, such as Hyderabad West. Switch products on or off for a whole group on the Availability page.",
        "items": [],
    },
    "locations.notifysignup": {
        "intro": "Individual sign-ups from people waiting for their area. The Notify list page shows them per PIN code.",
        "items": [],
    },
    "locations.pinhistory": {"intro": "Every change to a PIN code's status, with who made it. Read-only.", "items": []},
    "logistics.route": {"intro": "Raw route records. Build and manage routes from the Order map and Routes pages.", "items": []},
}
HELP["pin_new"] = HELP["pin_edit"]


def get(key):
    return HELP.get(key)
