SKILL = {
    "slug": "data-analysis",
    "title": "Data Analysis",
    "tagline": "Turn raw numbers from sales, school, and business records into clear decisions people can trust.",
    "outcome": "Clean messy data, summarise it with spreadsheets and SQL, build honest charts and dashboards, and present findings that help a Nigerian business, school, or organisation decide what to do next.",
    "tools": ["Microsoft Excel", "Google Sheets", "SQL", "Power BI", "Looker Studio", "Notebook and pen for planning"],
    "levels": [
        {
            "title": "Basic",
            "summary": "Build a firm foundation in spreadsheets: organise records neatly, clean common errors, use everyday formulas, and draw charts that a busy reader understands at once.",
            "modules": [
                {
                    "title": "Spreadsheets First Steps",
                    "lessons": [
                        {
                            "title": "What Data Analysis Really Does",
                            "minutes": 25,
                            "notes": "Data analysis means answering a useful question with records, not merely arranging numbers neatly. A provision shop owner in Onitsha may ask which products earn the most profit, while a school in Ibadan may ask which class needs extra support in Mathematics. Begin every task by writing the question, the decision it will guide, and the period covered. Then list the records you need, such as dates, items, quantities, prices, and costs. Separate facts from guesses and never change a figure to please anybody. A common mistake is opening a spreadsheet before knowing the question, which produces many tables and no clear answer. Good analysis ends with a finding, evidence for it, and a practical next step. Keep the question visible throughout, because it decides which details deserve attention and which can wait.",
                            "practice": "Write three questions a small Nigerian business could answer from its sales book, and list the exact records needed for each question.",
                            "check": "Can you state your question, the decision it supports, and the records required before touching a spreadsheet?",
                        },
                        {
                            "title": "Rows, Columns, and Tidy Tables",
                            "minutes": 30,
                            "notes": "A tidy table has one row for each record and one column for each kind of information. For a student register, each row is one student, while columns hold name, class, subject, and score. Keep one header row at the top, use short clear headings, and do not merge cells inside the data because merged cells confuse sorting and formulas. Avoid blank rows in the middle, repeated headings, and totals mixed among records. Store dates as real dates and money as numbers, not as text with extra words. A common mistake is writing two pieces of information in one cell, such as a name and phone number together. Tidy structure makes every later step faster, safer, and easier to check.",
                            "practice": "Create a tidy table of twenty imaginary shop sales with date, product, quantity, unit price, and amount columns.",
                            "check": "Does each row hold one record, each column one kind of information, and every heading describe its column clearly?",
                        },
                        {
                            "title": "Sorting, Filtering, and Finding Records",
                            "minutes": 30,
                            "notes": "Sorting puts records in a useful order, while filtering shows only records that meet a condition. You can sort customers by amount spent, or filter sales to show only transfers received in June. Always select the whole table before sorting, otherwise names may separate from their amounts and silently corrupt the record. Use filters to inspect one class, one branch, one product, or unpaid invoices, then clear the filter before reporting totals. Freeze the top row so headings stay visible while scrolling. A common mistake is copying filtered rows without checking whether hidden rows were included. Before sharing any result, state the condition you used, such as paid orders only, so another person can repeat your work exactly. When sharing filtered results, remove the filter afterwards so the next person sees the complete record.",
                            "practice": "Using your sales table, sort by amount from highest to lowest, then filter to show one product and record its total quantity.",
                            "check": "When you sort, do complete rows move together, and can you explain exactly which records your filter is showing?",
                        },
                    ],
                },
                {
                    "title": "Cleaning Messy Data",
                    "lessons": [
                        {
                            "title": "Duplicates and Missing Values",
                            "minutes": 35,
                            "notes": "Duplicates and gaps quietly distort totals. The same transfer may be entered twice when two staff members update one file, and a missing phone number may stop a school from reaching a parent. First save a copy of the original file, then count rows before cleaning. Use duplicate highlighting or a remove-duplicates tool on a sensible set of columns, such as date, customer, product, and amount together, not amount alone. For missing values, ask whether the information is unknown, not applicable, or simply forgotten. Never fill a missing score or payment with zero unless zero is truly correct, because zero changes averages. Record how many rows you removed or corrected so your final total can be explained and audited. Keep the cleaned copy separate so corrections can always be compared with what was first received.",
                            "practice": "Take a sample list, deliberately add two duplicate rows and three blanks, then clean it and write down every change you made.",
                            "check": "Can you show the original row count, the cleaned row count, and a reason for every row removed?",
                        },
                        {
                            "title": "Fixing Names, Dates, and Numbers",
                            "minutes": 35,
                            "notes": "Inconsistent writing splits one thing into many false groups. Lagos, lagos, and Lagos State with extra spaces may appear as three places in a summary. Trim extra spaces, use consistent capitalisation, and agree one spelling for each product, class, or branch. Dates are another trap: write them in one clear format and confirm whether a date means day first or month first before importing. Numbers stored as text will not add correctly, and amounts typed with commas or currency words inside the cell may also fail. Use find and replace carefully on a copy, checking each change. A common mistake is correcting only the examples you noticed. Always search the full column for variations before summarising. Agree the standard spellings with the team so new entries stop recreating the same old variations.",
                            "practice": "Clean a column containing mixed spellings of three Nigerian cities and mixed date formats until each city appears under one name only.",
                            "check": "After cleaning, does each product, place, and person appear under exactly one consistent name?",
                        },
                        {
                            "title": "Checking Totals Before You Trust Them",
                            "minutes": 30,
                            "notes": "Never present a total you have not checked in at least two ways. Add a column directly, then compare it with a summary table or with the source record, such as a bank statement, receipt book, or class register. Check that quantities multiplied by unit prices equal the amounts shown, and investigate any difference, however small. Look for impossible values too: negative quantities, scores above the maximum, future dates, and phone numbers with too few digits. In Nigeria, cash, transfer, and point-of-sale payments should reconcile separately before they are combined. A common mistake is forcing figures to match by adjusting one number without evidence. A difference is a clue; trace it to its source and document the correction. Write the reconciled figure and date on the report so later readers know it was verified.",
                            "practice": "Reconcile a one-week sales table against separate cash and transfer totals, and list any difference with its likely cause.",
                            "check": "Have you confirmed your main total by a second method and explained every difference you found?",
                        },
                    ],
                },
                {
                    "title": "Basic Formulas and Summaries",
                    "lessons": [
                        {
                            "title": "SUM, AVERAGE, COUNT, MIN, and MAX",
                            "minutes": 35,
                            "notes": "Five formulas answer most everyday questions. SUM gives a total, AVERAGE gives the typical value, COUNT counts numbers, MIN finds the smallest value, and MAX finds the largest. A trader can total weekly sales, average daily takings, count transactions, and identify the weakest and strongest days. Select ranges carefully so headings and totals are not included twice. Remember that AVERAGE ignores blank cells but includes genuine zeros, so decide which is correct for absent students or days with no sales. Use cell references instead of typing numbers inside formulas, so results update when data changes. A common mistake is copying a formula into a new place without checking that it still points at the intended rows and columns. Label each result clearly, because an unlabelled number invites the wrong interpretation from busy readers.",
                            "practice": "Build a seven-day sales summary showing total, average, transaction count, lowest day, and highest day using formulas only.",
                            "check": "If you change one daily figure, do all five results update correctly without you retyping any number?",
                        },
                        {
                            "title": "IF, COUNTIF, and SUMIF for Conditions",
                            "minutes": 40,
                            "notes": "Conditional formulas answer questions with a rule attached. IF can label a student as Pass or Needs Support based on a score, COUNTIF can count unpaid invoices, and SUMIF can total sales for one branch or product. Write the condition in plain words first, then translate it into the formula. Use exact text matching for categories, which is another reason cleaning names matters: a misspelt branch will be left out of its total. Test formulas on a few rows where you already know the answer, especially values exactly on the boundary, such as a score of fifty. A common mistake is using greater-than when the rule requires greater-than-or-equal-to. Boundary errors affect real people, so test them deliberately. Keep the rule written beside the formula so future users understand why each record was classified.",
                            "practice": "From a class score list, count how many students scored at least fifty and total the scores of one chosen class using conditional formulas.",
                            "check": "Have you tested your formula on a boundary value and confirmed the label or count matches the rule exactly?",
                        },
                        {
                            "title": "Percentages, Shares, and Growth",
                            "minutes": 35,
                            "notes": "Percentages make comparisons fair when totals differ. A branch with higher sales may still have a lower profit margin, and a class with more students may produce more passes but a lower pass rate. Always name the base: a share is part divided by total, while growth is change divided by the earlier value. If sales rise from 200,000 naira to 250,000 naira, growth is twenty-five percent, not fifty percent. Format results as percentages only after calculating the fraction, and keep enough decimal places for the decision at hand. A common mistake is adding percentages from different bases together. Another is reporting a huge percentage rise from a tiny starting number without showing the actual amounts beside it. Round sensibly for presentation, but keep full precision underneath for any further calculations you perform.",
                            "practice": "Calculate each product share of monthly sales and the month-to-month growth rate, showing both amounts and percentages together.",
                            "check": "Can you name the base behind every percentage and show the real amounts beside it?",
                        },
                    ],
                },
                {
                    "title": "Charts That Speak Clearly",
                    "lessons": [
                        {
                            "title": "Choosing the Right Chart",
                            "minutes": 30,
                            "notes": "Choose a chart from the question, not from decoration. Use a bar chart to compare categories such as products, branches, or classes. Use a line chart to show change over time, such as weekly attendance or monthly revenue. Use a scatter chart to explore whether two measures move together, such as study hours and scores. Pie charts suit only a few parts of one whole and become unreadable with many slices. Avoid three-dimensional effects, which distort sizes and add nothing. A common mistake is charting raw totals when rates would be fairer, for example comparing branches of very different sizes. The right chart lets a reader grasp the main pattern within a few seconds. Test the chart on one colleague and ask what message they see before you present it.",
                            "practice": "For four different questions about a school or shop, choose a chart type for each and write one sentence defending each choice.",
                            "check": "Does your chart type match whether you are comparing categories, showing time, or exploring a relationship?",
                        },
                        {
                            "title": "Titles, Labels, and Honest Scales",
                            "minutes": 30,
                            "notes": "A chart must explain itself without you standing beside it. Give it a title that states the finding or subject, label both axes, show the unit such as naira or students, and note the period and source. Sort bars from largest to smallest when ranking matters, and use one strong colour for the key point with quieter colours elsewhere. Start bar chart axes at zero, because a shortened axis exaggerates small differences and misleads readers. Label important values directly instead of forcing people to guess from gridlines. A common mistake is a title like Chart One, which tells the reader nothing. Another is using red and green as the only distinction, which some readers cannot separate. Leave enough white space around the chart so labels remain readable on a small phone screen.",
                            "practice": "Redraw a plain bar chart with a clear title, axis labels, units, period, source note, and sorted bars.",
                            "check": "Could a stranger understand what is measured, for what period, and what the main point is within ten seconds?",
                        },
                        {
                            "title": "Reading a Chart Without Being Fooled",
                            "minutes": 30,
                            "notes": "Before believing any chart, ask four questions. What is being measured, and is it a total, an average, or a rate? What period and group does it cover, and who was left out? Does the axis start at zero, and are the intervals even? Is the change large in real terms, or only large as a percentage of a small base? A graph of fuel prices, school enrolment, or online sales can mislead through cropped dates or selective categories. Compare the chart with the underlying table whenever possible. A common mistake is treating two lines rising together as proof that one caused the other. Correlation suggests a question to investigate; it does not settle the cause. Ask who produced the chart and what decision they hope the audience will make from it.",
                            "practice": "Find or draw a misleading chart, then list at least three ways it could mislead and redraw it honestly.",
                            "check": "Can you identify the measure, period, included group, axis choices, and real size of change behind a chart?",
                        },
                    ],
                },
            ],
        },
        {
            "title": "Advanced",
            "summary": "Work confidently with larger tables: summarise with pivot tables, join records from several sources, query databases with SQL, and build dashboards that update as new data arrives.",
            "modules": [
                {
                    "title": "Working With Bigger Tables",
                    "lessons": [
                        {
                            "title": "Pivot Tables for Fast Summaries",
                            "minutes": 40,
                            "notes": "A pivot table summarises thousands of rows in seconds without writing formulas. Place a category such as branch in rows, a period such as month in columns, and amount in values to see sales by branch and month. You can switch the value from sum to count or average to answer a different question from the same data. Before pivoting, confirm the source table is tidy, headings are unique, and categories are cleaned, because every spelling variation becomes its own row. Refresh the pivot after adding new records, and check its grand total against a direct sum of the source. A common mistake is editing numbers inside the pivot itself. Correct the source data, then refresh, so the summary stays trustworthy.",
                            "practice": "Build a pivot table of sales by product and month, then change it to show transaction counts and average sale value.",
                            "check": "Does your pivot grand total match a direct sum of the source table after refreshing?",
                        },
                        {
                            "title": "Lookups: XLOOKUP, VLOOKUP, and INDEX with MATCH",
                            "minutes": 45,
                            "notes": "Lookups fetch matching information from another table, such as bringing a product price into an invoice or a student class into a results sheet. The key must match exactly in both tables, so clean extra spaces and agree whether codes are text or numbers. XLOOKUP is clearest where available; VLOOKUP works in older Excel but breaks if columns move; INDEX with MATCH is flexible and precise. Decide what should happen when no match exists: show a clear warning rather than a silent zero, because a missing price treated as free will ruin totals. A common mistake is copying a lookup down while the reference table range shifts. Lock the range or use a proper table so every row searches the full list.",
                            "practice": "Create a price list and an invoice sheet, then use a lookup to fill prices and calculate each line amount automatically.",
                            "check": "When a code has no match, does your sheet show a visible warning instead of a silent zero or blank?",
                        },
                        {
                            "title": "Combining Sheets and Sources Safely",
                            "minutes": 40,
                            "notes": "Real work rarely arrives in one file. A school may hold admissions, attendance, and results separately, while a business keeps orders, payments, and stock in different sheets. Before combining, list each source, its owner, its date range, and the key that links records, such as admission number or order code. Standardise headings and category spellings across sources first. When stacking monthly files, add a column naming the source month so any figure can be traced back. Watch for the same record appearing in two files after a transfer or correction. A common mistake is pasting values over formulas and losing the trail. Keep originals untouched, combine in a working copy, and reconcile row counts at every stage. Agree who owns each source file so corrections are made once, in the right place.",
                            "practice": "Combine three monthly sales sheets into one table with a source-month column, then reconcile the combined total with each month.",
                            "check": "Can you trace every combined row back to its original file and month, and do the totals reconcile?",
                        },
                    ],
                },
                {
                    "title": "SQL Basics",
                    "lessons": [
                        {
                            "title": "SELECT and WHERE: Asking a Database Questions",
                            "minutes": 45,
                            "notes": "SQL is the language used to question databases, which store records in tables much like spreadsheet sheets. SELECT names the columns you want, FROM names the table, and WHERE keeps only rows meeting a condition, such as orders paid in June or students in one class. Use exact values for categories and clear date boundaries, remembering that a date range should include the whole final day. Start by selecting a few columns and limiting rows while you explore, so you can inspect results quickly. A common mistake is using SELECT star in final work, which pulls unnecessary and sometimes sensitive columns. Name the columns you need, especially where phone numbers or payment details are involved, and share only what the task requires.",
                            "practice": "Write queries to list paid orders from one month and students in one class, choosing only the columns each answer needs.",
                            "check": "Does your query name its columns, table, and conditions clearly enough that another analyst could repeat it?",
                        },
                        {
                            "title": "ORDER BY, GROUP BY, and Aggregate Functions",
                            "minutes": 45,
                            "notes": "ORDER BY arranges results, while GROUP BY collapses rows into summaries. Together with SUM, COUNT, AVG, MIN, and MAX, they answer questions such as total sales per branch, average score per subject, or number of orders per day. Every column you select beside an aggregate must either be grouped or aggregated, otherwise the database cannot know which value to show. Use HAVING to filter after grouping, for example branches whose monthly sales pass a target, and WHERE to filter rows before grouping. A common mistake is averaging averages from groups of different sizes, which gives small groups too much weight. Return to the raw rows and average once, or weight each group by its count. Sort grouped results by the measure that matters so the largest or weakest groups stand out.",
                            "practice": "Write queries for total and average sales per branch, then filter to branches above a target you set.",
                            "check": "Can you explain the difference between filtering rows with WHERE and filtering groups with HAVING in your own query?",
                        },
                        {
                            "title": "JOINs: Connecting Related Tables",
                            "minutes": 50,
                            "notes": "Databases split information across tables to avoid repetition: orders hold customer codes, while a customers table holds names and phone numbers. A JOIN reconnects them through the shared key. An inner join keeps only rows with a match on both sides, while a left join keeps every row from the first table and shows blanks where no match exists. Choose deliberately: unpaid orders without payment records matter, and an inner join would hide them. Before trusting a join, count rows before and after, because duplicate keys can multiply records and inflate totals. A common mistake is joining on names instead of codes, since two customers may share a name. Always join on stable, unique identifiers. Check a few joined rows against the original records before summarising anything for a manager.",
                            "practice": "Join an orders table to a customers table twice, once with an inner join and once with a left join, and compare row counts.",
                            "check": "Can you explain which rows each join kept or dropped, and why the row count changed or stayed the same?",
                        },
                    ],
                },
                {
                    "title": "Better Cleaning and Data Quality",
                    "lessons": [
                        {
                            "title": "Validation Rules That Prevent Errors",
                            "minutes": 35,
                            "notes": "Cleaning is necessary, but preventing errors at entry is better. Data validation can restrict a column to a dropdown list of branches, require scores between zero and one hundred, or reject dates in the future. Dropdowns are especially valuable where staff type on phones and spelling drifts under pressure. Protect formula cells so they are not overwritten, while leaving entry cells open and clearly coloured. Provide a short instruction at the top of the sheet explaining what belongs in each column. A common mistake is adding validation after months of messy entry and assuming old rows now comply; they do not, so audit existing data separately. Good templates quietly save hours of correction every single week. Review rejected entries monthly, because repeated mistakes often reveal unclear instructions rather than careless staff.",
                            "practice": "Build an entry template with dropdowns for category, a score range rule, and protected formula cells, then test it with bad entries.",
                            "check": "Does your template reject an invalid category, an impossible score, and an accidental overwrite of a formula?",
                        },
                        {
                            "title": "Outliers: Real Signal or Entry Error",
                            "minutes": 40,
                            "notes": "An outlier is a value far from the rest, such as one sale ten times larger than usual or a delivery time of ninety days. It may be a typing error, like an extra zero, or a genuine bulk order from a school or company. Never delete an outlier merely because it looks strange. Check the source document, ask the person who recorded it, and compare related fields such as quantity and unit price. Report results with and without extreme values when they strongly affect the average, and consider the median, which resists distortion. A common mistake is quietly removing inconvenient figures to make performance look smooth. Honest analysis explains unusual values instead of hiding them from decision makers. Note unusual events, such as bulk orders or closures, beside the data for future readers.",
                            "practice": "Examine a sales list containing three extreme values, classify each as error or genuine with evidence, and compare mean and median.",
                            "check": "For every outlier you kept or removed, can you point to evidence rather than a feeling that it looked wrong?",
                        },
                        {
                            "title": "Documenting Steps So Work Can Be Repeated",
                            "minutes": 30,
                            "notes": "Analysis that cannot be repeated cannot be trusted. Keep a simple log naming each source file, the date received, rows before and after cleaning, rules applied, and questions still open. Save originals read-only, work in dated copies, and name files so the newest version is obvious without opening five documents. In SQL, keep the query text with the report; in spreadsheets, add a notes sheet explaining formulas and assumptions. This protects you when a manager asks why last month figure changed after a correction. A common mistake is relying on memory, which fades within weeks. Ten minutes of notes today can save a full day of reconstruction when an auditor, client, or new colleague asks questions. Update the log as you work, not from memory at the end of a long day.",
                            "practice": "Write a one-page analysis log for a past exercise covering sources, cleaning steps, row counts, assumptions, and open questions.",
                            "check": "Could a colleague repeat your analysis from your notes alone and reach the same figures?",
                        },
                    ],
                },
                {
                    "title": "Dashboards",
                    "lessons": [
                        {
                            "title": "Planning a Dashboard Around Decisions",
                            "minutes": 35,
                            "notes": "A dashboard is a single view that helps someone decide and act, not a wall of every chart you can make. Start with the audience: a shop owner needs daily sales, stock warnings, and unpaid credit; a head teacher needs attendance, pass rates, and classes needing support. Choose a small set of key measures, define each one precisely, and agree how often it updates. Place the most important figure first, in large clear type, with comparisons against target or last period. A common mistake is copying a finance report onto one screen and calling it a dashboard. If a number would not change any decision, leave it off the main view and keep it in supporting detail. Review the dashboard with its users monthly and remove measures nobody has acted on recently.",
                            "practice": "Sketch a one-page dashboard plan for a shop or school, naming the audience, five measures, definitions, and update frequency.",
                            "check": "For each measure on your plan, can you name the decision it informs and the person who acts on it?",
                        },
                        {
                            "title": "Key Performance Indicators and Targets",
                            "minutes": 35,
                            "notes": "A key performance indicator is a measure tied to a goal, with a target and a time frame. Revenue alone can mislead if costs rise faster, so pair it with profit margin, repeat customers, or collection rate. In a school, pass rate should sit beside attendance and completion, so improvement is not bought by excluding weaker students. Define the formula, source, and owner for every indicator, and keep definitions stable so trends remain meaningful. Use colour sparingly to flag status against target, and always show the actual number beside the colour. A common mistake is choosing indicators that are easy to count rather than important. Another is changing a definition quietly and celebrating a false improvement. Set targets that stretch performance without encouraging staff to manipulate records or hide problems.",
                            "practice": "Define four indicators for a business or school with formula, source, target, time frame, and the action triggered when off target.",
                            "check": "Is every indicator defined precisely enough that two people calculating it separately would get the same value?",
                        },
                        {
                            "title": "Building and Checking a Live Dashboard",
                            "minutes": 50,
                            "notes": "Build dashboards from clean, structured tables so new rows flow into summaries automatically. In Excel or Google Sheets, use proper tables, pivot tables, and charts linked to them; in Power BI or Looker Studio, connect the source and set a refresh schedule. Add filters for period, branch, or class, but set sensible defaults so the opening view answers the main question immediately. Test with a phone screen, since many Nigerian managers will open the dashboard on mobile data between other tasks. Reconcile every headline figure against the source before sharing, and label the last updated time clearly. A common mistake is a beautiful dashboard fed by stale data. Freshness and accuracy matter more than decoration. Keep a manual spot-check routine even after automation, because silent source changes can break summaries.",
                            "practice": "Build a small dashboard with three headline figures, two charts, and one filter, then reconcile each figure against the source table.",
                            "check": "Does the dashboard update correctly with new rows, show its last updated time, and remain readable on a phone?",
                        },
                    ],
                },
            ],
        },
        {
            "title": "Pro",
            "summary": "Analyse for real decisions: frame sharp questions, segment and forecast, write stronger SQL, tell a clear story with evidence, and deliver portfolio-ready work to a professional standard.",
            "modules": [
                {
                    "title": "Analysis for Decisions",
                    "lessons": [
                        {
                            "title": "Framing the Question and the Decision",
                            "minutes": 40,
                            "notes": "Professional analysis starts before any tool is opened. Meet the decision maker and pin down the choice to be made, the deadline, the options being considered, and what evidence would change their mind. A request like analyse our sales is too vague; sharpen it into whether to open a second branch in a named area, stock more of a product line, or change prices before the festive season. Agree the measure of success, the comparison group, and the limits of the data available. Write a short brief and confirm it, because a week of polished work on the wrong question helps nobody. A common mistake is accepting every request at face value. Skilled analysts respectfully challenge unclear briefs early. If the decision cannot be named, pause and clarify before collecting or cleaning any data.",
                            "practice": "Turn three vague requests into sharp analysis briefs naming the decision, options, success measure, comparison, and deadline.",
                            "check": "Does your brief state what decision will be made, by whom, and what evidence could change the choice?",
                        },
                        {
                            "title": "Segments, Cohorts, and Funnels",
                            "minutes": 50,
                            "notes": "Averages hide the groups that matter. Segmentation splits results by branch, product, class, channel, or customer type so strong and weak areas become visible. Cohort analysis follows a group that started together, such as students admitted in one year or customers who first bought in January, to see whether they stay, progress, or drop away. Funnel analysis tracks steps in a process, for example enquiries, visits, payments, and repeat purchases, to find where people are lost. Always show group sizes beside rates, because a segment of five people can swing wildly. A common mistake is slicing data until a flattering subgroup appears by chance. Choose segments tied to real actions a manager can take. Compare segments over the same period so seasonal effects do not create false winners and losers.",
                            "practice": "Segment a sales or results dataset three ways, then build a simple funnel from enquiry to repeat purchase with counts and rates.",
                            "check": "Does every segment show its size beside its rate, and does each segment suggest an action someone can take?",
                        },
                        {
                            "title": "Trends, Seasonality, and Simple Forecasts",
                            "minutes": 50,
                            "notes": "Nigerian demand often follows seasons and calendars: school resumption, harvest periods, Ramadan, Christmas, salary weeks, and rainy-season transport difficulties. Before forecasting, plot at least a full year where possible and mark known events that explain peaks and dips. Separate trend from season by comparing the same month across years, not only with the previous month. A simple forecast can extend the trend and apply last year seasonal pattern, but present a range with assumptions rather than one false-precise number. Check your method by forecasting a past period and measuring the error. A common mistake is projecting a short festive spike forward as if it were permanent growth. Honest forecasts state uncertainty plainly. Update forecasts as new months arrive and record how far earlier predictions were from reality.",
                            "practice": "Plot twenty-four months of imaginary sales, mark seasonal events, and produce a three-month forecast range with stated assumptions.",
                            "check": "Have you separated trend from seasonality, tested your method on past data, and presented a range instead of one number?",
                        },
                    ],
                },
                {
                    "title": "Advanced SQL and Data Modelling",
                    "lessons": [
                        {
                            "title": "Subqueries and Common Table Expressions",
                            "minutes": 50,
                            "notes": "Complex questions become manageable when broken into named steps. A common table expression, written with WITH, lets you define a cleaned or filtered set first, then query it in the next step, much like preparing ingredients before cooking. Subqueries place one query inside another, useful for comparing each branch with the overall average or finding customers above a threshold. Named steps are easier to test: run each stage, check row counts, and confirm totals before building further. Keep column names meaningful so the final query reads like an explanation. A common mistake is writing one enormous query in a single attempt, then hunting errors blindly. Build in stages, verify each stage, and comment why each step exists. Name each stage after its purpose, such as paid_orders, so the logic explains itself clearly.",
                            "practice": "Rewrite a two-step question using a common table expression, checking row counts and totals at each stage before the final answer.",
                            "check": "Can you run and verify each stage of your query separately, and does each stage have a clear name and purpose?",
                        },
                        {
                            "title": "Window Functions for Rankings and Running Totals",
                            "minutes": 55,
                            "notes": "Window functions calculate across related rows without collapsing them. ROW_NUMBER can rank products within each branch, RANK can list top students per class while handling ties, and a running SUM can show cumulative sales through the month. The PARTITION BY clause defines the group, and ORDER BY inside the window defines the sequence. These tools answer questions that plain GROUP BY cannot, such as each customer latest order or month-to-month change using LAG. Test carefully on a small set where you can verify ranks by hand, especially where ties occur. A common mistake is confusing ranking across the whole table with ranking within groups. State the partition in plain words before writing the function. Decide in advance how ties should be handled, because ranking choices affect people and rewards.",
                            "practice": "Write queries ranking products within each branch and calculating a running monthly sales total, verifying both on a small sample.",
                            "check": "Can you state, in plain words, the group each window calculates within and the order it follows?",
                        },
                        {
                            "title": "Data Models: Facts, Dimensions, and Keys",
                            "minutes": 45,
                            "notes": "A good data model organises tables so questions are fast and consistent. Fact tables hold measurable events, such as sales, payments, or exam attempts, with amounts and dates. Dimension tables describe the context: product, branch, student, subject, and calendar. Keys connect them, and a date dimension makes month, term, and year reporting reliable instead of repeatedly extracting parts from dates. Agree one definition for each measure, such as revenue recognised on payment date or order date, and store it where every analyst can find it. A common mistake is building one giant table with repeated names and prices, which invites inconsistency. Model for the questions the organisation asks every week, not only for today request. Draw the model on paper first and test it against the ten questions asked most often.",
                            "practice": "Design a simple model for a shop or school naming fact tables, dimension tables, keys, and definitions for three key measures.",
                            "check": "Does your model separate measurable events from descriptive context, with clear keys and one agreed definition per measure?",
                        },
                    ],
                },
                {
                    "title": "Storytelling With Data",
                    "lessons": [
                        {
                            "title": "Building a Narrative From Findings",
                            "minutes": 40,
                            "notes": "Decision makers remember stories, not spreadsheet tours. Structure your presentation as situation, complication, evidence, and recommendation: what we expected, what the data shows instead, the proof, and what to do next. Lead with the headline finding, then support it with two or three strong charts, not fifteen weak ones. Each chart should carry one message stated in its title, such as weekend sales now drive half of monthly profit. Anticipate objections and prepare the supporting detail in an appendix. A common mistake is presenting in the order you did the analysis, forcing listeners through dead ends. Another is burying the recommendation at the end without an owner, cost, or time frame attached. Rehearse the story aloud and cut any slide that does not strengthen the main recommendation.",
                            "practice": "Turn one analysis into a five-slide story: headline, two evidence charts, recommendation with owner and timing, and risks.",
                            "check": "Does your story open with the finding, support it with few strong charts, and end with an owned recommendation?",
                        },
                        {
                            "title": "Presenting to Non-Technical Audiences",
                            "minutes": 35,
                            "notes": "Respect your audience by translating, not dumbing down. Replace jargon with plain words: say repeat customers instead of retention cohort, and explain any necessary term once with a concrete example. Use familiar comparisons, such as naira per week or students per class, and round numbers to the precision the decision needs. Watch the room: pause after the headline, invite questions, and keep detail ready without forcing it on everyone. For audiences reading on phones, send a short summary first with the key chart, then the full file. A common mistake is reading every number aloud from a dense table. Another is defending your method when the audience is asking about the decision itself. End by restating the decision needed, the deadline, and who owns the next step.",
                            "practice": "Rewrite a technical findings paragraph in plain English for a shop owner or head teacher, keeping every key number accurate.",
                            "check": "Could a smart reader with no statistics background repeat your finding and recommendation after one reading?",
                        },
                        {
                            "title": "Ethics, Privacy, and Honest Reporting",
                            "minutes": 40,
                            "notes": "Analysts hold power over how people and businesses are seen, so honesty is a professional duty. Never cherry-pick dates, hide unfavourable segments, or adjust axes to exaggerate a result your client wants. Protect personal data: collect only what is needed, restrict access to phone numbers and payment details, anonymise examples, and follow Nigerian data protection expectations when handling customer or student records. State limitations plainly, including missing records and uncertain causes, so decisions are made with open eyes. If asked to falsify figures for a loan, grant, or inspection, refuse and offer an honest alternative. A common mistake is treating privacy as an afterthought. Trust, once lost through careless data handling, is very hard to rebuild. When in doubt, ask whether you would defend the method openly to the people affected.",
                            "practice": "Review a sample report and list three ethical or privacy risks, then rewrite the risky parts honestly without weakening the message.",
                            "check": "Have you shown unfavourable evidence fairly, protected personal data, and stated the limits of your analysis clearly?",
                        },
                    ],
                },
                {
                    "title": "Portfolio and Workplace Practice",
                    "lessons": [
                        {
                            "title": "An End-to-End Portfolio Project",
                            "minutes": 60,
                            "notes": "A strong portfolio project proves you can finish real work, not only follow tutorials. Choose a question with a believable Nigerian context, such as which products drive profit for a small retailer or where students lose marks across subjects. Use clean, permitted data or create realistic synthetic data and label it as such. Show the full journey: brief, source description, cleaning log, analysis, charts, dashboard, and recommendations with limitations. Publish a short write-up that a hiring manager can read in five minutes, with the headline finding first. A common mistake is a folder of disconnected charts with no question or conclusion. Another is copying a famous foreign dataset with no local relevance or personal insight. Ask a peer to review the write-up and note where the reasoning becomes hard to follow.",
                            "practice": "Plan and complete one portfolio project with brief, cleaning log, three charts, a dashboard view, and written recommendations.",
                            "check": "Does your project show a clear question, documented cleaning, honest evidence, and a recommendation a manager could act on?",
                        },
                        {
                            "title": "Reproducibility, Files, and Version Habits",
                            "minutes": 40,
                            "notes": "Professional work survives staff changes and hard questions. Keep raw data separate from cleaned data and outputs, name files with dates and versions, and store queries and notes beside results. Where possible, automate refresh steps so monthly reporting is a short checked routine rather than a fresh struggle each time. Record definitions and assumptions in one place, and never overwrite the only copy of a source file. Back up important work in a second location, mindful of data costs and access control. A common mistake is final-final-v3 naming with no record of what changed. Another is analysis living only on one laptop. Reproducible habits signal reliability to employers and clients alike. Treat documentation as part of the deliverable, not an optional extra when time allows.",
                            "practice": "Reorganise one project into raw, cleaned, analysis, and output folders with a README note explaining files, definitions, and refresh steps.",
                            "check": "Could another analyst find your sources, rerun your steps, and update the report next month without asking you anything?",
                        },
                        {
                            "title": "Client Briefs, Interviews, and Delivering Value",
                            "minutes": 45,
                            "notes": "Employers and clients buy judgement, not tool lists. In interviews, explain a project as problem, approach, finding, and impact, and be ready to discuss a mistake you caught through checking. With clients, agree scope, deliverables, data access, timeline, and price in writing before starting, and confirm who owns the data and the final files. Deliver in the format the client can actually use, often a clear spreadsheet or dashboard plus a one-page summary, and walk them through it briefly. Follow up after delivery to learn whether the recommendation worked. A common mistake is promising certainty the data cannot support. Another is underpricing by ignoring cleaning and documentation time, which is where much of the real work lives. Keep records of outcomes after delivery, because proven impact strengthens every future proposal you write.",
                            "practice": "Prepare a two-minute spoken summary of your portfolio project and a written client scope covering deliverables, timeline, data access, and price.",
                            "check": "Can you explain your value as problem, approach, finding, and impact, with scope and limits agreed in writing?",
                        },
                    ],
                },
            ],
        },
    ],
}
