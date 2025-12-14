# PoreVetted - Clean Build

A simple, maintainable ingredient checker for acne-prone skin.

## Quick Start (Local Testing)

```bash
pip install flask requests
python app.py
# Open http://localhost:5000
```

## Deploy to Railway (Recommended - Free Tier)

1. Create account at [railway.app](https://railway.app)
2. Click "New Project" → "Deploy from GitHub"
3. Connect your GitHub and select this repo
4. Railway auto-detects Python and deploys
5. Go to Settings → Domains → Add custom domain: porevetted.com

## Deploy to Render (Alternative - Free Tier)

1. Create account at [render.com](https://render.com)
2. New → Web Service → Connect GitHub
3. Select repo, Render auto-detects Python
4. Add custom domain in settings

## Domain Setup (Replit → New Host)

Your domain stays yours. Just update DNS:

1. In Replit, go to your domain settings
2. Change the A record or CNAME to point to your new host
3. Railway/Render will give you the target address

## Email Setup (Zoho Mail - Free)

Get `contact@porevetted.com` working:

1. Sign up at [zoho.com/mail](https://zoho.com/mail) (free plan)
2. Add domain: porevetted.com
3. In Replit domain DNS, add these records:

**MX Records:**
```
Priority: 10  Host: mx.zoho.com
Priority: 20  Host: mx2.zoho.com
Priority: 50  Host: mx3.zoho.com
```

**TXT Record (SPF):**
```
v=spf1 include:zoho.com ~all
```

**TXT Record (DKIM):** Zoho will provide this after setup

4. Verify in Zoho dashboard
5. Create `contact@porevetted.com` mailbox

## Environment Variables

Optional - only needed for Sephora URL scraping:

```
SCRAPER_API_KEY=your_key_here
SECRET_KEY=any_random_string
```

## Files

```
app.py              - Main Flask app (276 lines)
templates/index.html - Frontend
static/style.css     - Styling
ingredients.csv      - Ingredient database
requirements.txt     - Python dependencies
Dockerfile          - Container config
railway.json        - Railway config
```

## Test Cases

**Should FAIL:**
- CeraVe Moisturizing Cream (cetearyl alcohol + ceteareth-20 combo)
- Any product with coconut oil, isopropyl myristate

**Should PASS:**
- Paula's Choice 2% BHA
- Products with only water, glycerin, niacinamide, hyaluronic acid
