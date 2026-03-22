import re

with open('temp_page.tsx', 'r') as f:
    page = f.read()

with open('/Users/facundolopezscala/coding-repos/flick-app/flick/frontend/src/app/dashboard/watchers/[id]/page.tsx', 'r') as f:
    target = f.read()

# get CreateEditModal
modal_match = re.search(r'function CreateEditModal\(\{.*?^\}', page, re.MULTILINE | re.DOTALL)
if not modal_match:
    print("Could not find CreateEditModal")
    exit(1)

modal_code = modal_match.group(0)
modal_code = modal_code.replace('CreateEditModal', 'EditModal')
modal_code = modal_code.replace('{mode === "create" ? "New Watcher" : "Edit Watcher"}', 'Edit Watcher')
modal_code = modal_code.replace('{mode === "create" ? "Deploy Watcher" : "Save Changes"}', 'Save Changes')

# replace in target
target = re.sub(r'function EditModal\(\{.*?^\}', modal_code, target, flags=re.MULTILINE | re.DOTALL)

with open('/Users/facundolopezscala/coding-repos/flick-app/flick/frontend/src/app/dashboard/watchers/[id]/page.tsx', 'w') as f:
    f.write(target)
    
print("Fixed!")
