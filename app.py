"""
PoreVetted - Acne-Safe Ingredient Checker
Clean rebuild - minimal, fast, maintainable
"""

from flask import Flask, render_template, request, jsonify
import csv
import re
import os
import requests
from datetime import datetime

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-key-change-in-prod')

# ---------------------------------------------------------------------------
# INGREDIENT DATABASE
# ---------------------------------------------------------------------------

def load_ingredients_db():
    """Load the comedogenic ingredients database from CSV."""
    ingredients = []
    csv_path = os.path.join(os.path.dirname(__file__), 'ingredients.csv')
    
    try:
        with open(csv_path, 'r', encoding='utf-8') as f:
            # Read all lines
            lines = f.readlines()
            
            for line in lines[1:]:  # Skip header
                # Parse CSV line (handle quotes and commas)
                parts = []
                current = ""
                in_quotes = False
                for char in line:
                    if char == '"':
                        in_quotes = not in_quotes
                    elif char == ',' and not in_quotes:
                        parts.append(current.strip().strip('"'))
                        current = ""
                    else:
                        current += char
                parts.append(current.strip().strip('"'))
                
                if len(parts) >= 5:
                    name = parts[0].lower().strip()
                    if name and name != 'name':
                        try:
                            severity = int(parts[3]) if parts[3].isdigit() else 0
                        except:
                            severity = 0
                        
                        ingredients.append({
                            'name': name,
                            'aliases': [a.strip().lower() for a in parts[1].split(';') if a.strip()],
                            'severity': severity,
                            'category': parts[2] if len(parts) > 2 else '',
                            'why': parts[4] if len(parts) > 4 else '',
                        })
    except FileNotFoundError:
        print("Warning: ingredients.csv not found")
    except Exception as e:
        print(f"Warning: Error loading ingredients: {e}")
    
    return ingredients

INGREDIENTS_DB = None

def get_db():
    global INGREDIENTS_DB
    if INGREDIENTS_DB is None:
        INGREDIENTS_DB = load_ingredients_db()
    return INGREDIENTS_DB

# ---------------------------------------------------------------------------
# INGREDIENT PARSING & CHECKING
# ---------------------------------------------------------------------------

def parse_ingredients(text):
    """Split ingredient text into individual ingredients."""
    # Normalize separators
    text = re.sub(r'[;\n\r|]+', ',', text)
    
    # Split on commas, but be careful with parentheses
    parts = []
    current = ""
    paren_depth = 0
    
    for char in text:
        if char == '(':
            paren_depth += 1
            current += char
        elif char == ')':
            paren_depth = max(0, paren_depth - 1)
            current += char
        elif char == ',' and paren_depth == 0:
            if current.strip():
                parts.append(current.strip())
            current = ""
        else:
            current += char
    
    if current.strip():
        parts.append(current.strip())
    
    # Clean and dedupe
    seen = set()
    result = []
    for p in parts:
        p = p.strip()
        p = re.sub(r'\s+', ' ', p)  # Collapse whitespace
        if p and p.lower() not in seen and len(p) > 1:
            seen.add(p.lower())
            result.append(p)
    
    return result

# Phrases that look like triggers but are actually GOOD (e.g., "fragrance free")
SAFE_PHRASES = ['fragrance free', 'fragrance-free', 'oil free', 'oil-free', 
                'paraben free', 'paraben-free', 'alcohol free', 'alcohol-free']

def is_safe_phrase(text):
    """Check if this is a 'free from' claim, not a trigger."""
    text_lower = text.lower()
    return any(safe in text_lower for safe in SAFE_PHRASES)

def check_ingredient(ingredient, db):
    """Check if a single ingredient is a trigger. Returns (is_trigger, info)."""
    ing_lower = ingredient.lower().strip()
    
    # Skip safe phrases
    if is_safe_phrase(ing_lower):
        return False, None
    
    for trigger in db:
        # Check main name
        if trigger['name'] == ing_lower:
            return True, trigger
        
        # Check aliases
        for alias in trigger['aliases']:
            if alias == ing_lower:
                return True, trigger
        
        # Check if trigger name is contained in ingredient (with word boundary)
        # e.g., "ceteareth-20" in "peg-40/ceteareth-20"
        if len(trigger['name']) > 5:
            pattern = r'(?:^|[\s/\-])' + re.escape(trigger['name']) + r'(?:[\s/\-]|$)'
            if re.search(pattern, ing_lower):
                return True, trigger
    
    return False, None

def analyze_ingredients(ingredient_list):
    """Analyze a list of ingredients and return categorized results."""
    db = get_db()
    
    safe = []
    monitor = []
    problematic = []
    
    # Track for combo detection
    has_cetearyl = False
    has_ceteareth20 = False
    
    for ing in ingredient_list:
        is_trigger, info = check_ingredient(ing, db)
        
        # Track combo ingredients
        ing_lower = ing.lower()
        if 'cetearyl alcohol' in ing_lower:
            has_cetearyl = True
        if 'ceteareth-20' in ing_lower or 'ceteareth 20' in ing_lower:
            has_ceteareth20 = True
        
        if not is_trigger:
            safe.append({'name': ing, 'note': None})
        else:
            severity = info['severity']
            item = {
                'name': ing,
                'note': info['why'],
                'category': info['category'],
                'severity': severity
            }
            
            # Severity 0-1 = safe (includes beneficial ingredients like ceramides)
            # Severity 2 = monitor (mild comedogens)
            # Severity 3 = problematic (known pore-cloggers)
            if severity <= 1:
                safe.append(item)
            elif severity == 2:
                monitor.append(item)
            else:  # severity >= 3
                problematic.append(item)
    
    # COMBO DETECTION: Cetearyl Alcohol + Ceteareth-20 is worse together
    if has_cetearyl and has_ceteareth20:
        problematic.append({
            'name': '⚠️ Cetearyl Alcohol + Ceteareth-20 (Combo)',
            'note': 'These ingredients together are more comedogenic than separately',
            'category': 'combo',
            'severity': 3
        })
    
    # Determine overall status
    if problematic:
        status = 'fail'
        message = '❌ Fail – Contains known acne-triggering ingredients.'
    elif monitor:
        status = 'monitor'
        message = '⚠️ Monitor – Contains ingredients that may affect acne-prone skin.'
    else:
        status = 'pass'
        message = '✅ Pass – No acne-triggering ingredients detected.'
    
    return {
        'status': status,
        'message': message,
        'safe': safe,
        'monitor': monitor,
        'problematic': problematic,
        'total': len(ingredient_list)
    }

# ---------------------------------------------------------------------------
# URL SCRAPING (Sephora only for now - others need manual paste)
# ---------------------------------------------------------------------------

def scrape_sephora(url):
    """Scrape ingredients from Sephora product page."""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        # Try ScraperAPI if available
        api_key = os.environ.get('SCRAPER_API_KEY')
        if api_key:
            from urllib.parse import quote
            proxy_url = f"https://api.scraperapi.com?api_key={api_key}&url={quote(url)}"
            response = requests.get(proxy_url, timeout=30)
        else:
            response = requests.get(url, headers=headers, timeout=10)
        
        if response.status_code != 200:
            return None, "Could not fetch page"
        
        html = response.text
        
        # Extract ingredientDesc from Sephora's embedded JSON
        match = re.search(r'"ingredientDesc":"([^"]+)"', html)
        if not match:
            return None, "Could not find ingredients on page"
        
        ingredients = match.group(1)
        # Clean up escaped characters
        ingredients = ingredients.replace('\\n', ' ').replace('\\/', '/').replace('\\"', '"')
        # Remove HTML tags
        ingredients = re.sub(r'<[^>]+>', ' ', ingredients)
        # Collapse whitespace
        ingredients = re.sub(r'\s+', ' ', ingredients).strip()
        
        # Extract brand/product for display
        brand_match = re.search(r'"brandName":"([^"]+)"', html)
        brand = brand_match.group(1) if brand_match else None
        
        title_match = re.search(r'<title>([^<]+)</title>', html)
        product = None
        if title_match:
            product = title_match.group(1).split('|')[0].strip()
            if brand and f' - {brand}' in product:
                product = product.replace(f' - {brand}', '').strip()
        
        return {
            'ingredients': ingredients,
            'brand': brand,
            'product': product
        }, None
        
    except Exception as e:
        return None, str(e)

def scrape_url(url):
    """Route URL to appropriate scraper."""
    url_lower = url.lower()
    
    if 'sephora.com' in url_lower:
        return scrape_sephora(url)
    else:
        return None, "URL scraping currently works best with Sephora. For other sites, please copy and paste the ingredients directly."

# ---------------------------------------------------------------------------
# ROUTES
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/check', methods=['POST'])
def check():
    """Check ingredients from form submission."""
    ingredients_text = request.form.get('ingredients', '').strip()
    
    if not ingredients_text:
        return jsonify({'error': 'Please enter some ingredients'}), 400
    
    ingredient_list = parse_ingredients(ingredients_text)
    
    if not ingredient_list:
        return jsonify({'error': 'Could not parse any ingredients'}), 400
    
    result = analyze_ingredients(ingredient_list)
    return jsonify(result)

@app.route('/scrape', methods=['POST'])
def scrape():
    """Scrape ingredients from a product URL."""
    data = request.get_json()
    url = data.get('url', '').strip() if data else ''
    
    if not url:
        return jsonify({'error': 'URL is required'}), 400
    
    if not url.startswith('https://'):
        return jsonify({'error': 'Only HTTPS URLs are allowed'}), 400
    
    result, error = scrape_url(url)
    
    if error:
        return jsonify({'error': error}), 422
    
    return jsonify(result)

@app.route('/subscribe', methods=['POST'])
def subscribe():
    """Save email and return affiliate recommendations."""
    data = request.get_json()
    email = data.get('email', '').strip().lower() if data else ''
    
    if not email or '@' not in email:
        return jsonify({'error': 'Valid email required'}), 400
    
    # Log the subscription
    flagged = data.get('flagged_ingredient', 'unknown')
    timestamp = datetime.now().isoformat()
    
    with open('subscribers.csv', 'a') as f:
        f.write(f'{timestamp},{email},{flagged}\n')
    
    # Return affiliate recommendations
    recommendations = [
        {
            'name': 'CeraVe Foaming Facial Cleanser',
            'category': 'Cleanser',
            'tagline': 'Dermatologist recommended, non-comedogenic',
            'url': 'https://www.amazon.com/dp/B01N1LL62W?tag=porevetted-20',
            'price': '$15.99'
        },
        {
            'name': "Paula's Choice 2% BHA Exfoliant",
            'category': 'Treatment',
            'tagline': 'Unclogs pores, reduces breakouts',
            'url': 'https://www.amazon.com/dp/B00949CTQQ?tag=porevetted-20',
            'price': '$32.00'
        },
        {
            'name': 'The Ordinary Niacinamide 10%',
            'category': 'Serum',
            'tagline': 'Controls oil, minimizes pores',
            'url': 'https://www.amazon.com/dp/B07Q1SJHV9?tag=porevetted-20',
            'price': '$6.50'
        },
        {
            'name': 'Vanicream Daily Facial Moisturizer',
            'category': 'Moisturizer',
            'tagline': "Hypoallergenic, won't clog pores",
            'url': 'https://www.amazon.com/dp/B003XWG880?tag=porevetted-20',
            'price': '$14.49'
        }
    ]
    
    return jsonify({
        'success': True,
        'message': 'Your acne-safe alternatives are unlocked!',
        'recommendations': recommendations
    })

# ---------------------------------------------------------------------------
# RUN
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_DEBUG', 'false').lower() == 'true'
    app.run(host='0.0.0.0', port=port, debug=debug)
