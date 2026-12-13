from rag import retrieve_context

question = "c'est quoi emsi?"

context = retrieve_context(question)

print("\nRetrieved Context:\n")
print(context)
