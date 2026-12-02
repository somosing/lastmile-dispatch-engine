from dispatch_engine.schemas import BatchInput
from pydantic import ValidationError
import pytest

def test_reject_oversized_order():
    with pytest.raises(ValidationError):
        BatchInput.model_validate({'depot':[50.0,6.0],'orders':[{'id':'a','lat':50.0,'lon':6.0,'grams':1001,'crates':1}], 'vehicles':[{'id':'v','grams':1000,'crates':5}]})
