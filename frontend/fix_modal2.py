import re

def get_file_contents(path):
    with open(path, 'r') as f:
        return f.read()

def write_file_contents(path, content):
    with open(path, 'w') as f:
        f.write(content)

page_path = '/Users/facundolopezscala/coding-repos/flick-app/flick/frontend/src/app/dashboard/watchers/page.tsx'
id_path = '/Users/facundolopezscala/coding-repos/flick-app/flick/frontend/src/app/dashboard/watchers/[id]/page.tsx'

page_content = get_file_contents(page_path)
id_content = get_file_contents(id_path)

# Extract CreateEditModal from page.tsx
modal_match = re.search(r'function CreateEditModal\(\{.*?^\}', page_content, re.MULTILINE | re.DOTALL)
if modal_match:
    modal_code = modal_match.group(0)
    # Rename it to EditModal for the detail page
    modal_code = modal_code.replace('function CreateEditModal(', 'function EditModal(')
    # the mode === "create" ? ... : "Save Changes" is around line 681, let's fix it for the detail page
    modal_code = modal_code.replace('mode === "create" ? "Deploy Watcher" : "Save Changes"', '"Save Changes"')
    
    # Replace the EditModal in id_path
    id_content = re.sub(r'function EditModal\(\{.*?^\}', modal_code, id_content, flags=re.MULTILINE | re.DOTALL)
    write_file_contents(id_path, id_content)
    print("Successfully replaced EditModal")
else:
    print("Could not find CreateEditModal")
