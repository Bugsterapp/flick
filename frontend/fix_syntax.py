import sys

def fix_file(path):
    with open(path, 'r') as f:
        content = f.read()

    # Find the modal closing tags
    target_start = content.find('            </motion.div>\n          </div>')
    if target_start == -1:
        print(f"Could not find target in {path}")
        return

    # Replace the broken closing sequence with a clean one
    broken_sequence = """            </motion.div>
          </div>

          <div className="px-8 py-5 border-t border-dark-900/10 bg-white flex items-center justify-between mt-auto z-10 relative">
            <div>
              {activeStep !== "identity" && (
                <button
                  onClick={() => {
                    const currentIndex = STEPS.findIndex(s => s.id === activeStep);
                    setActiveStep(STEPS[currentIndex - 1].id);
                  }}
                  className="px-4 py-2 text-dark-600 text-sm font-semibold rounded-xl hover:bg-vanilla-100 transition-colors"
                >
                  Back
                </button>
              )}
            </div>
            
            <div className="flex items-center gap-3">
              {activeStep === "limits" ? (
                <button
                  onClick={onSave}
                  disabled={!draft.name.trim()}
                  className="px-6 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-dark-900/90 disabled:opacity-40 disabled:cursor-not-allowed transition-transform duration-150 ease-out shadow-sm active:scale-[0.97]"
                >
                  {mode === "create" ? "Deploy Watcher" : "Save Changes"}
                </button>
              ) : (
                <button
                  onClick={() => {
                    const currentIndex = STEPS.findIndex(s => s.id === activeStep);
                    setActiveStep(STEPS[currentIndex + 1].id);
                  }}
                  className="px-5 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-dark-900/90 flex items-center gap-2 transition-transform duration-150 ease-out shadow-sm active:scale-[0.97]"
                >
                  Next <ChevronRight className="w-4 h-4" />
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}"""

    # For the EditModal in detail page, it has "Save Changes" hardcoded.
    broken_sequence_detail = broken_sequence.replace('{mode === "create" ? "Deploy Watcher" : "Save Changes"}', 'Save Changes')
    
    # Let's just do a clean regex replacement from </motion.div> to the end of the file.
    import re
    # Match from </motion.div> to the end of the file for the modal function
    pattern = r'</motion\.div>\s*</div>\s*<div className="px-8 py-5 border-t border-dark-900/10 bg-white flex items-center justify-between mt-auto z-10 relative">.*?\n\s*\}\)'

    clean_closing = """            </motion.div>
          </div>

          <div className="px-8 py-5 border-t border-dark-900/10 bg-white flex items-center justify-between mt-auto z-10 relative">
            <div>
              {activeStep !== "identity" && (
                <button
                  onClick={() => {
                    const currentIndex = STEPS.findIndex(s => s.id === activeStep);
                    setActiveStep(STEPS[currentIndex - 1].id);
                  }}
                  className="px-4 py-2 text-dark-600 text-sm font-semibold rounded-xl hover:bg-vanilla-100 transition-colors"
                >
                  Back
                </button>
              )}
            </div>
            
            <div className="flex items-center gap-3">
              {activeStep === "limits" ? (
                <button
                  onClick={onSave}
                  disabled={!draft.name.trim()}
                  className="px-6 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-dark-900/90 disabled:opacity-40 disabled:cursor-not-allowed transition-transform duration-150 ease-out shadow-sm active:scale-[0.97]"
                >
                  {is_create ? "{mode === 'create' ? 'Deploy Watcher' : 'Save Changes'}" : "Save Changes"}
                </button>
              ) : (
                <button
                  onClick={() => {
                    const currentIndex = STEPS.findIndex(s => s.id === activeStep);
                    setActiveStep(STEPS[currentIndex + 1].id);
                  }}
                  className="px-5 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-dark-900/90 flex items-center gap-2 transition-transform duration-150 ease-out shadow-sm active:scale-[0.97]"
                >
                  Next <ChevronRight className="w-4 h-4" />
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}"""

    # Use regex to find everything from </motion.div> to the end of the component
    
    # It's easier to just use prettier to see the error.
    # The error is that we have an extra `)` somewhere or an extra `}`.
    
    pass

# We will just write a hard-coded fixed end string and replace it.
