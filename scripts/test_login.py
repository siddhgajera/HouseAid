import urllib.request, http.cookiejar, urllib.parse, sys

LOGIN='http://127.0.0.1:8000/provider/login/'
DASH='http://127.0.0.1:8000/provider/dashboard/'
email='tp@example.com'
password='password123'

cj=http.cookiejar.CookieJar()
opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
# Fetch login page to get csrftoken
r=opener.open(LOGIN, timeout=10)
body=r.read().decode('utf-8', errors='ignore')
csrftoken=None
for c in cj:
    if c.name=='csrftoken':
        csrftoken=c.value
        break
if not csrftoken:
    print('No csrftoken cookie, cookies:', list((c.name,c.value) for c in cj))

form={'email': email, 'password': password, 'csrfmiddlewaretoken': csrftoken}
data=urllib.parse.urlencode(form).encode()
headers={'Referer': LOGIN}
req=urllib.request.Request(LOGIN, data=data, headers=headers)
try:
    resp=opener.open(req, timeout=10)
    print('POST response URL:', resp.geturl())
    content=resp.read(2000).decode('utf-8', errors='ignore')
    print('POST response snippet:\n', content)
except Exception as e:
    # If server returned HTTPError (500), print response body to see traceback
    try:
        import urllib.error
        if isinstance(e, urllib.error.HTTPError):
            body = e.read().decode('utf-8', errors='ignore')
            print('POST HTTPError:', e.code)
            print('POST response body:\n', body)
        else:
            print('POST error:', e)
    except Exception:
        print('POST error (no body):', e)
    sys.exit(1)

# Now fetch dashboard
try:
    r=opener.open(DASH, timeout=10)
    print('DASH URL:', r.geturl(), 'STATUS', r.getcode())
    c=r.read(2000).decode('utf-8', errors='ignore')
    print('DASH snippet:\n', c)
except Exception as e:
    print('DASH error:', e)
    sys.exit(1)
