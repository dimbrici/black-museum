normalise copies a frozen Txn and then writes its fields with object.__setattr__, defeating the immutability the model declares.
Build the new record with dataclasses.replace.
