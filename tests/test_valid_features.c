#include <stdio.h>
#include <stdlib.h>

struct Calculator;
struct Main;

struct Calculator {
    int modifier;
    int (*function_compute)(void*, int, int);
};

struct Main {
};

struct Calculator* new_Calculator(void);
int Calculator_function_compute(void* self_raw, int base, int doubleIt);
struct Main* new_Main(void);
void Main_function_main(char** args);

struct Calculator* new_Calculator(void) {
    struct Calculator* self = (struct Calculator*) malloc(sizeof(struct Calculator));
    self->function_compute = Calculator_function_compute;
    return self;
}

struct Main* new_Main(void) {
    struct Main* self = (struct Main*) malloc(sizeof(struct Main));
    return self;
}

int Calculator_function_compute(void* self_raw, int base, int doubleIt) {
    struct Calculator* self = (struct Calculator*) self_raw;
    int _t_1 = 5;
    self->modifier = _t_1;
    if (!(doubleIt)) goto if_else_1;
    if_then_3:
    int _t_2 = 2;
    int _t_3 = base * _t_2;
    int _t_4 = _t_3 + self->modifier;
    return _t_4;
    goto if_end_2;
    if_else_1:
    int _t_5 = base + self->modifier;
    return _t_5;
    if_end_2:
}

void Main_function_main(char** args) {
    struct Calculator* _t_1 = new_Calculator();
    struct Calculator* calc = _t_1;
    int _t_2 = 10;
    int _t_3 = 2;
    int _t_4 = 3;
    int _t_5 = _t_3 * _t_4;
    int _t_6 = _t_2 + _t_5;
    int result = _t_6;
    printf("%d\n", result);
    int _t_7 = 20;
    int _t_8 = 1;
    int _t_9 = calc->function_compute(calc, _t_7, _t_8);
    int dynamicResult = _t_9;
    printf("%d\n", dynamicResult);
}

int main(int argc, char** argv) {
    (void)argc;
    Main_function_main(argv);
    return 0;
}
