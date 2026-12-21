import sys,platform,importlib.util,json,shutil
print('DeliveryChain environment doctor')
print('OS:',platform.platform()); print('Python:',sys.version)
print('Python >=3.11:',sys.version_info >= (3,11))
for x in ['workswarm','mcp','pyrfc','pyodbc']:
 print(x+':',bool(importlib.util.find_spec(x)))
for x in ['git','node','docker']:
 print(x+':',shutil.which(x) or 'not found (optional)')
