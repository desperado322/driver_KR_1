class Calculator:
    @staticmethod
    def add(a, b): return a + b

    @staticmethod
    def divide(a, b):
        if b == 0: raise ZeroDivisionError
        return a / b

    @staticmethod
    def sum_array(arr): return sum(arr)

    @staticmethod
    def sort_ascending(arr): return sorted(arr)




