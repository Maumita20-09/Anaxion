"""
SocketIO event name constants.
Import these everywhere to avoid magic strings.
"""

# Pipeline events
PROMPT_RECEIVED       = "pipeline:prompt_received"
LAYER_REGEX           = "pipeline:layer_regex"
LAYER_SPACY           = "pipeline:layer_spacy"
LAYER_SEMANTIC        = "pipeline:layer_semantic"
ML_CLASSIFICATION     = "pipeline:ml_classification"
LAYER_LLM             = "pipeline:layer_llm"
ENTITIES_DETECTED     = "pipeline:entities_detected"
TOKENIZATION_COMPLETE = "pipeline:tokenization_complete"
SENT_TO_LLM           = "pipeline:sent_to_llm"
RAW_RESPONSE          = "pipeline:raw_response"
RESTORATION_STARTED   = "pipeline:restoration_started"
FINAL_RESPONSE        = "pipeline:final_response"
AUDIT_SAVED           = "pipeline:audit_saved"
PIPELINE_ERROR        = "pipeline:error"

# Feedback / model events
FEEDBACK_STORED       = "feedback:stored"
RETRAIN_COMPLETE      = "model:retrain_complete"
RETRAIN_ERROR         = "model:retrain_error"
